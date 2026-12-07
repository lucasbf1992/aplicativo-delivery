"""Leitura, validação e gravação do merchant completo nas tabelas do ERP.

Todo caminho de escrita (ERP, importação) termina em `gravar`, e toda alteração do ERP passa por
`alterar`: o merchant é montado no formato Open Delivery, alterado como dicionário, validado pelo
schema `Merchant` e pelas referências entre objetos, e só então gravado. Assim o banco não guarda
nada que o GET /v1/merchant não consiga devolver.
"""

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import Base
from app.core.security import generate_api_key, hash_api_key
from app.models.catalog import (
    AvailabilityRow,
    CategoryRow,
    ItemOfferRow,
    ItemRow,
    MenuRow,
    OptionGroupRow,
    OptionRow,
)
from app.models.integration import MerchantIntegrationRow
from app.models.merchant import MerchantRow, ServiceHoursRow, ServiceRow
from app.schemas.opendelivery import merchant as od


class NaoEncontrado(Exception):
    pass


class Conflito(Exception):
    pass


class CatalogoInvalido(Exception):
    def __init__(self, erros: list[str]) -> None:
        super().__init__("; ".join(erros))
        self.erros = erros


def agora() -> datetime:
    return datetime.now(UTC)


def _utc(valor: datetime) -> datetime:
    # SQLite não guarda fuso; normalizamos para UTC antes de gravar.
    return valor.astimezone(UTC) if valor.tzinfo else valor.replace(tzinfo=UTC)


def _sem(objeto: dict, chave: str) -> dict:
    return {k: v for k, v in objeto.items() if k != chave}


# ---------------------------------------------------------------- validação


def validar_referencias(doc: od.Merchant) -> None:
    """Regras que o schema sozinho não cobre: IDs únicos e referências que precisam resolver."""
    erros: list[str] = []

    def ids(objetos: Sequence[Any], nome: str) -> set[str]:
        vistos: set[str] = set()
        for obj in objetos:
            if obj.id in vistos:
                erros.append(f"{nome}: id duplicado {obj.id}")
            vistos.add(obj.id)
        return vistos

    grupos = doc.optionGroups or []
    disponibilidades = doc.availabilities or []
    ids(doc.services, "services")
    menus = ids(doc.menus, "menus")
    categorias = ids(doc.categories, "categories")
    ofertas = ids(doc.itemOffers, "itemOffers")
    itens = ids(doc.items, "items")
    grupos_ids = ids(grupos, "optionGroups")
    disp_ids = ids(disponibilidades, "availabilities")
    ids([o for g in grupos for o in g.options or []], "options")

    for s in doc.services:
        if s.menuId not in menus:
            erros.append(f"services {s.id}: menuId {s.menuId} não existe em menus")
        if s.serviceType == "DELIVERY" and s.serviceArea is None:
            erros.append(f"services {s.id}: DELIVERY exige serviceArea")
    for m in doc.menus:
        for c in m.categoryId:
            if c not in categorias:
                erros.append(f"menus {m.id}: categoria {c} não existe")
    for c in doc.categories:
        for o in c.itemOfferId or []:
            if o not in ofertas:
                erros.append(f"categories {c.id}: itemOffer {o} não existe")
        for a in c.availabilityId or []:
            if a not in disp_ids:
                erros.append(f"categories {c.id}: availability {a} não existe")
    for o in doc.itemOffers:
        if o.itemId not in itens:
            erros.append(f"itemOffers {o.id}: item {o.itemId} não existe")
        for a in o.availabilityId or []:
            if a not in disp_ids:
                erros.append(f"itemOffers {o.id}: availability {a} não existe")
        for g in o.optionGroupsId or []:
            if g not in grupos_ids:
                erros.append(f"itemOffers {o.id}: optionGroup {g} não existe")
    for g in grupos:
        if g.minPermitted > g.maxPermitted:
            erros.append(f"optionGroups {g.id}: minPermitted > maxPermitted")
        for op in g.options or []:
            if op.itemId is not None and op.itemId not in itens:
                erros.append(f"options {op.id}: item {op.itemId} não existe")

    if erros:
        raise CatalogoInvalido(erros)


# ---------------------------------------------------------------- leitura


async def _linhas(session: AsyncSession, modelo: type[Base], merchant_id: str) -> list[Any]:
    stmt = select(modelo).where(modelo.merchant_id == merchant_id).order_by(modelo.position)
    return list((await session.scalars(stmt)).all())


async def ler(session: AsyncSession, merchant_id: str) -> od.Merchant:
    """Monta o `Merchant` da spec a partir do banco. Coleções vazias opcionais são omitidas."""
    cabecalho = await session.get(MerchantRow, merchant_id)
    if cabecalho is None:
        raise NaoEncontrado(f"merchant {merchant_id} não existe")

    horarios = {h.service_id: h.data for h in await _linhas(session, ServiceHoursRow, merchant_id)}
    opcoes: dict[str, list[dict]] = {}
    for op in await _linhas(session, OptionRow, merchant_id):
        opcoes.setdefault(op.option_group_id, []).append(op.data)
    grupos = [
        {**g.data, "options": opcoes.get(g.id)}
        for g in await _linhas(session, OptionGroupRow, merchant_id)
    ]
    disponibilidades = [a.data for a in await _linhas(session, AvailabilityRow, merchant_id)]
    servicos = [
        {**s.data, "serviceHours": horarios[s.id]}
        for s in await _linhas(session, ServiceRow, merchant_id)
    ]
    doc = {
        "lastUpdate": cabecalho.last_update,
        "TTL": cabecalho.ttl,
        "id": cabecalho.id,
        "status": cabecalho.status,
        "basicInfo": cabecalho.basic_info,
        "services": servicos,
        "menus": [m.data for m in await _linhas(session, MenuRow, merchant_id)],
        "categories": [c.data for c in await _linhas(session, CategoryRow, merchant_id)],
        "itemOffers": [o.data for o in await _linhas(session, ItemOfferRow, merchant_id)],
        "items": [i.data for i in await _linhas(session, ItemRow, merchant_id)],
        "optionGroups": grupos or None,
        "availabilities": disponibilidades or None,
    }
    return od.Merchant.model_validate(doc)


# ---------------------------------------------------------------- gravação


async def _sincronizar(
    session: AsyncSession,
    modelo: type[Base],
    merchant_id: str,
    linhas: list[tuple[str, dict, dict[str, Any]]],
) -> None:
    """Deixa as linhas do merchant iguais à lista recebida: insere, atualiza e apaga o que sobrou.

    Cada item é (id, dados, colunas_extras). ID de outro merchant é conflito, nunca sobrescrita.
    """
    existentes = {
        linha.id: linha
        for linha in await _linhas(session, modelo, merchant_id)  # type: ignore[arg-type]
    }
    vistos: set[str] = set()
    for posicao, (id_, dados, extras) in enumerate(linhas):
        if id_ in vistos:
            raise CatalogoInvalido([f"{modelo.__tablename__}: id duplicado {id_}"])
        vistos.add(id_)
        linha = existentes.pop(id_, None)
        if linha is None:
            if await session.get(modelo, id_) is not None:
                raise Conflito(f"{modelo.__tablename__} {id_} já pertence a outro merchant")
            linha = modelo(id=id_, merchant_id=merchant_id)
            session.add(linha)
        linha.position = posicao
        linha.data = dados
        for coluna, valor in extras.items():
            setattr(linha, coluna, valor)
    if existentes:
        # Apagar serviço ou grupo leva junto horários e opções (ON DELETE CASCADE).
        await session.execute(delete(modelo).where(modelo.id.in_(list(existentes))))  # type: ignore[attr-defined]


async def _sincronizar_colecoes(session: AsyncSession, merchant_id: str, doc: dict) -> None:
    def status(d: dict) -> dict[str, Any]:
        return {"status": d.get("status")}

    servicos = doc["services"]
    await _sincronizar(
        session,
        ServiceRow,
        merchant_id,
        [(s["id"], _sem(s, "serviceHours"), status(s)) for s in servicos],
    )
    await _sincronizar(
        session,
        ServiceHoursRow,
        merchant_id,
        [(s["serviceHours"]["id"], s["serviceHours"], {"service_id": s["id"]}) for s in servicos],
    )
    await _sincronizar(session, MenuRow, merchant_id, [(m["id"], m, {}) for m in doc["menus"]])
    await _sincronizar(
        session,
        CategoryRow,
        merchant_id,
        [(c["id"], c, status(c)) for c in doc["categories"]],
    )
    await _sincronizar(
        session, ItemRow, merchant_id, [(i["id"], i, status(i)) for i in doc["items"]]
    )
    await _sincronizar(
        session,
        ItemOfferRow,
        merchant_id,
        [(o["id"], o, status(o)) for o in doc["itemOffers"]],
    )
    grupos = doc.get("optionGroups") or []
    await _sincronizar(
        session,
        OptionGroupRow,
        merchant_id,
        [(g["id"], _sem(g, "options"), status(g)) for g in grupos],
    )
    await _sincronizar(
        session,
        OptionRow,
        merchant_id,
        [
            (o["id"], o, {"option_group_id": g["id"], **status(o)})
            for g in grupos
            for o in g.get("options") or []
        ],
    )
    await _sincronizar(
        session,
        AvailabilityRow,
        merchant_id,
        [(a["id"], a, {}) for a in doc.get("availabilities") or []],
    )


async def gravar(session: AsyncSession, doc: od.Merchant) -> tuple[bool, str | None]:
    """Cria ou atualiza o merchant inteiro, com o `lastUpdate` que ele trouxer.

    Devolve (criado, api_key). A api_key só volta quando o merchant é criado agora.
    Não faz commit: quem chama decide.
    """
    momento = agora()
    cabecalho = await session.get(MerchantRow, doc.id)
    chave: str | None = None
    if cabecalho is None:
        chave = generate_api_key()
        cabecalho = MerchantRow(id=doc.id, api_key_hash=hash_api_key(chave), created_at=momento)
        session.add(cabecalho)
    cabecalho.status = str(doc.status)
    cabecalho.ttl = doc.TTL
    cabecalho.last_update = _utc(doc.lastUpdate)
    cabecalho.basic_info = doc.basicInfo.to_od()
    cabecalho.updated_at = momento
    await session.flush()
    await _sincronizar_colecoes(session, doc.id, doc.to_od())
    await session.flush()
    return chave is not None, chave


async def alterar(
    session: AsyncSession,
    merchant_id: str,
    mutacao: Callable[[dict], None],
    *,
    tocar: bool = True,
) -> od.Merchant:
    """Aplica `mutacao` sobre o merchant em formato Open Delivery, valida e grava.

    `tocar=True` põe `lastUpdate` em agora: é o que a OA usa para saber que o cardápio mudou.
    Em qualquer erro, desfaz tudo (rollback) e relança a exceção.
    """
    try:
        doc = (await ler(session, merchant_id)).to_od()
        mutacao(doc)
        if tocar:
            doc["lastUpdate"] = agora()
        novo = od.Merchant.model_validate(doc)
        validar_referencias(novo)
        await gravar(session, novo)
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return novo


def documento_novo(corpo) -> od.Merchant:
    """Merchant vazio (sem cardápio) a partir do cadastro do ERP. ID padrão: "<CNPJ>-<uuid>"."""
    from uuid import uuid4

    merchant_id = corpo.id or f"{corpo.basicInfo.document}-{uuid4()}"
    return od.Merchant.model_validate(
        {
            "lastUpdate": agora(),
            "TTL": corpo.TTL,
            "id": merchant_id,
            "status": corpo.status,
            "basicInfo": corpo.basicInfo.to_od(),
            "services": [],
            "menus": [],
            "categories": [],
            "itemOffers": [],
            "items": [],
        }
    )


async def criar(session: AsyncSession, doc: od.Merchant) -> str:
    """Cadastra um merchant novo e devolve a API key gerada."""
    if await session.get(MerchantRow, doc.id) is not None:
        raise Conflito(f"merchant {doc.id} já existe")
    try:
        validar_referencias(doc)
        _, chave = await gravar(session, doc)
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    assert chave is not None
    return chave


async def remover(session: AsyncSession, merchant_id: str) -> None:
    cabecalho = await session.get(MerchantRow, merchant_id)
    if cabecalho is None:
        raise NaoEncontrado(f"merchant {merchant_id} não existe")
    await session.delete(cabecalho)
    await session.commit()


async def rotacionar_chave(session: AsyncSession, merchant_id: str) -> str:
    """Gera nova API key; a antiga deixa de funcionar imediatamente."""
    cabecalho = await session.get(MerchantRow, merchant_id)
    if cabecalho is None:
        raise NaoEncontrado(f"merchant {merchant_id} não existe")
    chave = generate_api_key()
    cabecalho.api_key_hash = hash_api_key(chave)
    await session.commit()
    return chave


async def listar(session: AsyncSession) -> list[MerchantRow]:
    return list((await session.scalars(select(MerchantRow).order_by(MerchantRow.id))).all())


async def merchant_da_chave(session: AsyncSession, chave: str) -> str | None:
    """Merchant dono da API key: a chave do próprio merchant ou a de algum vínculo com OA."""
    h = hash_api_key(chave)
    merchant_id = await session.scalar(select(MerchantRow.id).where(MerchantRow.api_key_hash == h))
    if merchant_id is not None:
        return merchant_id
    return await session.scalar(
        select(MerchantIntegrationRow.merchant_id).where(MerchantIntegrationRow.api_key_hash == h)
    )
