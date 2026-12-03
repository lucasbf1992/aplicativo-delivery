async def test_erp_health(erp_client):
    response = await erp_client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_mock_oa_health(mock_oa_client):
    response = await mock_oa_client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
