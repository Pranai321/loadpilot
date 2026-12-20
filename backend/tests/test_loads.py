import pytest
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import loads
from app.models import InboundEmail

LOAD = {
    "reference_number": "4521",
    "origin": "Dallas, TX",
    "destination": "Atlanta, GA",
    "pickup_date": "2026-01-15",
    "posted_rate": "1850.00",
    "max_rate": "2100.50",
}


async def post_load(client: AsyncClient, org: dict[str, str], **changes: object) -> Response:
    return await client.post("/api/loads", json={**LOAD, **changes}, headers=org)


async def create_carrier_id(client: AsyncClient, org: dict[str, str]) -> int:
    body = {"name": "Fast Freight", "mc_number": "123456", "email": "dispatch@fast.example"}
    response = await client.post("/api/carriers", json=body, headers=org)
    return response.json()["id"]


async def test_create_load(client: AsyncClient, org_a: dict[str, str]) -> None:
    response = await post_load(client, org_a, posted_rate=1850)

    assert response.status_code == 201
    load = response.json()
    assert load.pop("id") > 0
    assert load.pop("created_at")
    assert load == {**LOAD, "status": "open", "carrier_id": None}


async def test_get_load(client: AsyncClient, org_a: dict[str, str]) -> None:
    carrier_id = await create_carrier_id(client, org_a)
    load = (await post_load(client, org_a, carrier_id=carrier_id, status="covered")).json()

    response = await client.get(f"/api/loads/{load['id']}", headers=org_a)

    assert response.status_code == 200
    assert response.json() == load
    assert load["carrier_id"] == carrier_id
    assert load["status"] == "covered"


async def test_update_load_changes_only_the_sent_fields(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    carrier_id = await create_carrier_id(client, org_a)
    load = (await post_load(client, org_a)).json()
    changes = {"status": "covered", "carrier_id": carrier_id}

    response = await client.patch(f"/api/loads/{load['id']}", json=changes, headers=org_a)

    assert response.status_code == 200
    assert response.json() == {**load, **changes}


async def test_null_carrier_id_removes_the_carrier(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    carrier_id = await create_carrier_id(client, org_a)
    load = (await post_load(client, org_a, carrier_id=carrier_id)).json()
    url = f"/api/loads/{load['id']}"

    response = await client.patch(url, json={"carrier_id": None}, headers=org_a)

    assert response.status_code == 200
    assert response.json()["carrier_id"] is None


async def test_delete_load(client: AsyncClient, org_a: dict[str, str]) -> None:
    load = (await post_load(client, org_a)).json()
    url = f"/api/loads/{load['id']}"

    response = await client.delete(url, headers=org_a)

    assert response.status_code == 204
    assert (await client.get(url, headers=org_a)).status_code == 404


async def test_deleting_a_carrier_keeps_its_loads(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    carrier_id = await create_carrier_id(client, org_a)
    load = (await post_load(client, org_a, carrier_id=carrier_id)).json()

    await client.delete(f"/api/carriers/{carrier_id}", headers=org_a)
    session.expunge_all()  # forget loaded rows, so the next request reads the database
    response = await client.get(f"/api/loads/{load['id']}", headers=org_a)

    assert response.status_code == 200
    assert response.json() == {**load, "carrier_id": None}


async def test_list_loads_uses_status_limit_and_offset(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    for number, status in (("1", "open"), ("2", "covered"), ("3", "open")):
        await post_load(client, org_a, reference_number=number, status=status)

    async def list_numbers(query: str) -> list[str]:
        response = await client.get(f"/api/loads?{query}", headers=org_a)
        return [load["reference_number"] for load in response.json()]

    assert await list_numbers("") == ["1", "2", "3"]
    assert await list_numbers("status=open") == ["1", "3"]
    assert await list_numbers("limit=1&offset=1") == ["2"]
    assert await list_numbers("status=open&limit=1&offset=1") == ["3"]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "status=lost"])
async def test_list_loads_rejects_bad_filters(
    client: AsyncClient, org_a: dict[str, str], query: str
) -> None:
    response = await client.get(f"/api/loads?{query}", headers=org_a)

    assert response.status_code == 422


async def test_list_loads_shows_only_own_rows(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    load_a = (await post_load(client, org_a)).json()
    load_b = (await post_load(client, org_b)).json()

    for query in ("", "?status=open"):
        assert (await client.get(f"/api/loads{query}", headers=org_a)).json() == [
            {**load_a, "offer_count": 0, "carrier_name": None}
        ]
        assert (await client.get(f"/api/loads{query}", headers=org_b)).json() == [
            {**load_b, "offer_count": 0, "carrier_name": None}
        ]


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
async def test_other_orgs_load_returns_404_and_is_unchanged(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str], method: str
) -> None:
    load_b = (await post_load(client, org_b)).json()
    url = f"/api/loads/{load_b['id']}"
    body = {"origin": "Hacked"} if method == "PATCH" else None

    response = await client.request(method, url, json=body, headers=org_a)

    assert response.status_code == 404
    assert response.json() == {"detail": "Load not found"}
    assert (await client.get(url, headers=org_b)).json() == load_b


async def test_other_orgs_carrier_is_not_found(
    client: AsyncClient,
    org_a: dict[str, str],
    org_b: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    carrier_b_id = await create_carrier_id(client, org_b)
    load = (await post_load(client, org_a)).json()
    url = f"/api/loads/{load['id']}"

    async def fail_on_save(session: AsyncSession) -> None:
        pytest.fail("The endpoint must reject the carrier before saving")

    monkeypatch.setattr(loads, "commit_load", fail_on_save)
    created = await post_load(client, org_a, reference_number="9", carrier_id=carrier_b_id)
    updated = await client.patch(url, json={"carrier_id": carrier_b_id}, headers=org_a)

    for response in (created, updated):
        assert response.status_code == 404
        assert response.json() == {"detail": "Carrier not found"}
    assert (await client.get(url, headers=org_a)).json() == load


async def test_database_also_rejects_another_orgs_carrier(
    client: AsyncClient,
    org_a: dict[str, str],
    org_b: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    carrier_b_id = await create_carrier_id(client, org_b)

    async def skip_check(*args: object) -> None:
        return None

    monkeypatch.setattr(loads, "get_carrier_or_404", skip_check)
    response = await post_load(client, org_a, carrier_id=carrier_b_id)

    assert response.status_code == 404
    assert response.json() == {"detail": "Carrier not found"}


async def test_org_id_in_the_body_is_ignored(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    org_b_id = (await client.get("/api/auth/me", headers=org_b)).json()["org_id"]

    created = await post_load(client, org_a, org_id=org_b_id)
    url = f"/api/loads/{created.json()['id']}"
    updated = await client.patch(url, json={"org_id": org_b_id}, headers=org_a)

    assert created.status_code == 201
    assert updated.status_code == 200
    assert (await client.get(url, headers=org_a)).status_code == 200
    assert (await client.get("/api/loads", headers=org_b)).json() == []


async def test_duplicate_reference_number_returns_409(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    await post_load(client, org_a)
    other = (await post_load(client, org_a, reference_number="9")).json()
    changes = {"reference_number": LOAD["reference_number"]}

    created = await post_load(client, org_a)
    updated = await client.patch(f"/api/loads/{other['id']}", json=changes, headers=org_a)

    assert created.status_code == 409
    assert updated.status_code == 409


async def test_two_orgs_can_use_the_same_reference_number(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    assert (await post_load(client, org_a)).status_code == 201
    assert (await post_load(client, org_b)).status_code == 201


@pytest.mark.parametrize(
    "invalid",
    [
        {"posted_rate": "3000", "max_rate": "2000"},
        {"posted_rate": "2100.51"},
        {"max_rate": "1849.99"},
        {"posted_rate": "0"},
        {"max_rate": "123456789.00"},
        {"max_rate": "2100.505"},
        {"status": "lost"},
        {"status": None},
        {"origin": " "},
        {"carrier_id": 99999999999},
    ],
)
async def test_invalid_load_returns_422(
    client: AsyncClient, org_a: dict[str, str], invalid: dict[str, object]
) -> None:
    load = (await post_load(client, org_a)).json()
    url = f"/api/loads/{load['id']}"

    created = await post_load(client, org_a, **{"reference_number": "9", **invalid})
    updated = await client.patch(url, json=invalid, headers=org_a)

    assert created.status_code == 422
    assert updated.status_code == 422
    assert (await client.get(url, headers=org_a)).json() == load


async def test_both_rates_can_change_together(client: AsyncClient, org_a: dict[str, str]) -> None:
    load = (await post_load(client, org_a)).json()
    changes = {"posted_rate": "3000.00", "max_rate": "3000.00"}

    response = await client.patch(f"/api/loads/{load['id']}", json=changes, headers=org_a)

    assert response.status_code == 200
    assert response.json() == {**load, **changes}


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("POST", "/api/loads"),
        ("GET", "/api/loads"),
        ("GET", "/api/loads/1"),
        ("PATCH", "/api/loads/1"),
        ("DELETE", "/api/loads/1"),
    ],
)
async def test_loads_without_a_token_return_401(client: AsyncClient, method: str, url: str) -> None:
    body = LOAD if method in ("POST", "PATCH") else None

    response = await client.request(method, url, json=body)

    assert response.status_code == 401


async def test_list_loads_filters_by_carrier_with_offer_count_and_carrier_name(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    carrier_id = await create_carrier_id(client, org_a)
    booked = (await post_load(client, org_a, reference_number="1", carrier_id=carrier_id)).json()
    unbooked = (await post_load(client, org_a, reference_number="2")).json()
    org_id = (await client.get("/api/auth/me", headers=org_a)).json()["org_id"]
    email = {"from_email": "d@fast.example", "subject": "Offer", "body": "$1900"}
    session.add_all(
        [
            InboundEmail(org_id=org_id, **email, load_id=booked["id"]),
            InboundEmail(org_id=org_id, **email, load_id=booked["id"]),
            InboundEmail(org_id=org_id, **email),
        ]
    )
    await session.commit()

    listing = (await client.get("/api/loads", headers=org_a)).json()
    assert listing == [
        {**booked, "offer_count": 2, "carrier_name": "Fast Freight"},
        {**unbooked, "offer_count": 0, "carrier_name": None},
    ]

    filtered = await client.get(f"/api/loads?carrier_id={carrier_id}", headers=org_a)
    assert filtered.status_code == 200
    assert [load["id"] for load in filtered.json()] == [booked["id"]]
    other_org = await client.get(f"/api/loads?carrier_id={carrier_id}", headers=org_b)
    assert other_org.json() == []


@pytest.mark.parametrize("query", ["carrier_id=0", "carrier_id=abc"])
async def test_list_loads_rejects_bad_carrier_filter(
    client: AsyncClient, org_a: dict[str, str], query: str
) -> None:
    response = await client.get(f"/api/loads?{query}", headers=org_a)

    assert response.status_code == 422
