import pytest
from httpx import AsyncClient, Response

CARRIER = {"name": "Fast Freight", "mc_number": "123456", "email": "dispatch@fast.example"}
NOT_FOUND = {"detail": "Carrier not found"}


async def post_carrier(client: AsyncClient, org: dict[str, str], **changes: object) -> Response:
    return await client.post("/api/carriers", json={**CARRIER, **changes}, headers=org)


async def test_create_carrier(client: AsyncClient, org_a: dict[str, str]) -> None:
    response = await post_carrier(client, org_a, name="  Fast Freight ")

    assert response.status_code == 201
    carrier = response.json()
    assert carrier.pop("id") > 0
    assert carrier.pop("created_at")
    assert carrier == {**CARRIER, "opted_out": False}


async def test_get_carrier(client: AsyncClient, org_a: dict[str, str]) -> None:
    carrier = (await post_carrier(client, org_a)).json()

    response = await client.get(f"/api/carriers/{carrier['id']}", headers=org_a)

    assert response.status_code == 200
    assert response.json() == carrier


async def test_update_carrier_changes_only_the_sent_fields(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    carrier = (await post_carrier(client, org_a)).json()
    url = f"/api/carriers/{carrier['id']}"

    response = await client.patch(url, json={"name": "New Name"}, headers=org_a)

    assert response.status_code == 200
    assert response.json() == {**carrier, "name": "New Name"}


async def test_delete_carrier(client: AsyncClient, org_a: dict[str, str]) -> None:
    carrier = (await post_carrier(client, org_a)).json()
    url = f"/api/carriers/{carrier['id']}"

    response = await client.delete(url, headers=org_a)

    assert response.status_code == 204
    assert (await client.get(url, headers=org_a)).status_code == 404


async def test_list_carriers_uses_limit_and_offset(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    for mc_number in ("1", "2", "3"):
        await post_carrier(client, org_a, mc_number=mc_number)

    everything = await client.get("/api/carriers", headers=org_a)
    page = await client.get("/api/carriers?limit=1&offset=1", headers=org_a)

    assert [carrier["mc_number"] for carrier in everything.json()] == ["1", "2", "3"]
    assert [carrier["mc_number"] for carrier in page.json()] == ["2"]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1"])
async def test_list_carriers_rejects_bad_paging(
    client: AsyncClient, org_a: dict[str, str], query: str
) -> None:
    response = await client.get(f"/api/carriers?{query}", headers=org_a)

    assert response.status_code == 422


async def test_list_carriers_shows_only_own_rows(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    carrier_a = (await post_carrier(client, org_a)).json()
    carrier_b = (await post_carrier(client, org_b)).json()

    assert (await client.get("/api/carriers", headers=org_a)).json() == [carrier_a]
    assert (await client.get("/api/carriers", headers=org_b)).json() == [carrier_b]


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
async def test_other_orgs_carrier_returns_404_and_is_unchanged(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str], method: str
) -> None:
    carrier_b = (await post_carrier(client, org_b)).json()
    url = f"/api/carriers/{carrier_b['id']}"
    body = {"name": "Hacked"} if method == "PATCH" else None

    response = await client.request(method, url, json=body, headers=org_a)

    assert response.status_code == 404
    assert response.json() == NOT_FOUND
    assert (await client.get(url, headers=org_b)).json() == carrier_b


async def test_org_id_in_the_body_is_ignored(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    org_b_id = (await client.get("/api/auth/me", headers=org_b)).json()["org_id"]

    created = await post_carrier(client, org_a, org_id=org_b_id)
    url = f"/api/carriers/{created.json()['id']}"
    updated = await client.patch(url, json={"org_id": org_b_id}, headers=org_a)

    assert created.status_code == 201
    assert updated.status_code == 200
    assert (await client.get(url, headers=org_a)).status_code == 200
    assert (await client.get("/api/carriers", headers=org_b)).json() == []


async def test_duplicate_mc_number_returns_409(client: AsyncClient, org_a: dict[str, str]) -> None:
    await post_carrier(client, org_a)
    other = (await post_carrier(client, org_a, mc_number="999")).json()

    created = await post_carrier(client, org_a)
    updated = await client.patch(
        f"/api/carriers/{other['id']}", json={"mc_number": CARRIER["mc_number"]}, headers=org_a
    )

    assert created.status_code == 409
    assert updated.status_code == 409


async def test_two_orgs_can_use_the_same_mc_number(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    assert (await post_carrier(client, org_a)).status_code == 201
    assert (await post_carrier(client, org_b)).status_code == 201


@pytest.mark.parametrize("invalid", [{"name": " "}, {"email": "not-an-email"}, {"name": None}])
async def test_invalid_carrier_returns_422(
    client: AsyncClient, org_a: dict[str, str], invalid: dict[str, str | None]
) -> None:
    carrier = (await post_carrier(client, org_a)).json()

    created = await post_carrier(client, org_a, mc_number="999", **invalid)
    updated = await client.patch(f"/api/carriers/{carrier['id']}", json=invalid, headers=org_a)

    assert created.status_code == 422
    assert updated.status_code == 422


async def test_too_large_id_returns_422(client: AsyncClient, org_a: dict[str, str]) -> None:
    response = await client.get("/api/carriers/99999999999", headers=org_a)

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("POST", "/api/carriers"),
        ("GET", "/api/carriers"),
        ("GET", "/api/carriers/1"),
        ("PATCH", "/api/carriers/1"),
        ("DELETE", "/api/carriers/1"),
    ],
)
async def test_carriers_without_a_token_return_401(
    client: AsyncClient, method: str, url: str
) -> None:
    body = CARRIER if method in ("POST", "PATCH") else None

    response = await client.request(method, url, json=body)

    assert response.status_code == 401
