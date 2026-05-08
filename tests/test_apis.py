"""Tests for API layer: correct URLs, params, headers, and HTTP methods."""

import httpx
import pytest
import respx

from slt_mcp.apis import (
    ACCOUNT_BASE_URL,
    BBVAS_BASE_URL,
    FAULT_BASE_URL,
    LTE_BASE_URL,
    MOBILE_BBVAS_BASE_URL,
    REFRESH_BASE_URL,
    X_IBM_CLIENT_ID,
    add_vas_data_bundle_postpaid,
    create_fault,
    get_bill_history,
    get_daily_usage,
    get_extra_gb_packages,
    get_gb_balance,
    get_last_payment,
    get_lte_free_unit_detail,
    get_lte_prepaid_package_list,
    get_lte_subscriber_status,
    get_lte_wallet_detail,
    get_reload_history,
    get_service_detail,
    get_vas_data_bundle_packages,
    lte_prepaid_add_delete_offer,
    purchase_extra_gb_postpaid,
    refresh_access_token,
    view_fault_list,
)

TOKEN = "test_bearer_token"
SUB_ID = "CEN2446071"
PHONE = "0112345678"
PKG = "WEB FAMILY PLUS"
ACC = "8042846232"
OK = {"isSuccess": True}


def _has_auth_header(request: httpx.Request) -> bool:
    return request.headers.get("Authorization") == f"Bearer {TOKEN}"


def _has_ibm_header(request: httpx.Request) -> bool:
    return request.headers.get("X-IBM-Client-Id") == X_IBM_CLIENT_ID


# ── 05. GB Balance ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_gb_balance_uses_subscriber_id_param():
    with respx.mock:
        route = respx.get(f"{BBVAS_BASE_URL}/UsageSummary").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_gb_balance(SUB_ID, TOKEN)
    assert route.calls[0].request.url.params["subscriberID"] == SUB_ID


@pytest.mark.asyncio
async def test_get_gb_balance_sends_auth_and_ibm_headers():
    with respx.mock:
        route = respx.get(f"{BBVAS_BASE_URL}/UsageSummary").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_gb_balance(SUB_ID, TOKEN)
    req = route.calls[0].request
    assert _has_auth_header(req)
    assert _has_ibm_header(req)


# ── 06.A. Get Extra GB Packages ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_extra_gb_packages_sends_subscriber_and_package_name():
    with respx.mock:
        route = respx.get(f"{BBVAS_BASE_URL}/GetExtraGBPackages").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_extra_gb_packages(SUB_ID, PKG, TOKEN)
    params = route.calls[0].request.url.params
    assert params["subscriberID"] == SUB_ID
    assert params["packageName"] == PKG


# ── 06.B. Purchase Extra GB ───────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_purchase_extra_gb_postpaid_is_post_request():
    with respx.mock:
        route = respx.post(f"{BBVAS_BASE_URL}/PurchaseExtraGBPostpaid").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await purchase_extra_gb_postpaid(SUB_ID, 1, commit_user=SUB_ID, access_token=TOKEN)
    assert route.called


@pytest.mark.asyncio
async def test_purchase_extra_gb_sends_channel_chatbot():
    with respx.mock:
        route = respx.post(f"{BBVAS_BASE_URL}/PurchaseExtraGBPostpaid").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await purchase_extra_gb_postpaid(SUB_ID, 5, commit_user=SUB_ID, access_token=TOKEN)
    assert route.calls[0].request.url.params["channel"] == "CHATBOT"


# ── 07. Daily Usage ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_daily_usage_zero_pads_single_digit_date():
    with respx.mock:
        route = respx.get(f"{BBVAS_BASE_URL}/CurrentMonthsDailyUsage").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_daily_usage(SUB_ID, 1, TOKEN)
    assert route.calls[0].request.url.params["billDate"] == "01"


@pytest.mark.asyncio
async def test_get_daily_usage_does_not_double_pad_two_digit_date():
    with respx.mock:
        route = respx.get(f"{BBVAS_BASE_URL}/CurrentMonthsDailyUsage").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_daily_usage(SUB_ID, 15, TOKEN)
    assert route.calls[0].request.url.params["billDate"] == "15"


# ── 09 & 10. Bill History / Last Payment ─────────────────────────────────────


@pytest.mark.asyncio
async def test_get_bill_history_sends_telephone_and_account():
    with respx.mock:
        route = respx.get(f"{ACCOUNT_BASE_URL}/BillHistoryRequestV2").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_bill_history(PHONE, ACC, TOKEN)
    params = route.calls[0].request.url.params
    assert params["telephoneNo"] == PHONE
    assert params["accountNo"] == ACC


@pytest.mark.asyncio
async def test_get_last_payment_hits_correct_endpoint():
    with respx.mock:
        route = respx.get(f"{ACCOUNT_BASE_URL}/BillPaymentRequestV2").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_last_payment(PHONE, ACC, TOKEN)
    assert route.called


# ── 11 & 12. VAS Bundle ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_vas_data_bundle_packages_uses_mobile_base_url():
    with respx.mock:
        route = respx.get(f"{MOBILE_BBVAS_BASE_URL}/GetVASDataBundlePackages").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_vas_data_bundle_packages(SUB_ID, PKG, TOKEN)
    assert route.called


@pytest.mark.asyncio
async def test_add_vas_data_bundle_postpaid_is_post():
    with respx.mock:
        route = respx.post(f"{MOBILE_BBVAS_BASE_URL}/AddVASDataBundlePostPaid").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await add_vas_data_bundle_postpaid(SUB_ID, 3, TOKEN)
    assert route.called


# ── 13. Service Detail ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_get_service_detail_is_post_with_telephone_no_as_query_param():
    with respx.mock:
        route = respx.post(f"{ACCOUNT_BASE_URL}/GetServiceDetailRequest").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_service_detail(PHONE, TOKEN)
    req = route.calls[0].request
    assert req.url.params["telephoneNo"] == PHONE


# ── 15 & 16. Fault ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_view_fault_list_sends_faulty_telephone_no():
    with respx.mock:
        route = respx.get(f"{FAULT_BASE_URL}/ViewFaultList").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await view_fault_list(PHONE, TOKEN)
    assert route.calls[0].request.url.params["faultyTelephoneNo"] == PHONE


@pytest.mark.asyncio
async def test_create_fault_sends_source_omini():
    with respx.mock:
        route = respx.post(f"{FAULT_BASE_URL}/CreateFaultRequestV2").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await create_fault("SVC001", PHONE, "BB", TOKEN)
    assert route.calls[0].request.url.params["Source"] == "OMINI"


@pytest.mark.asyncio
async def test_create_fault_sends_service_option():
    with respx.mock:
        route = respx.post(f"{FAULT_BASE_URL}/CreateFaultRequestV2").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await create_fault("SVC001", PHONE, "VOICE", TOKEN)
    assert route.calls[0].request.url.params["serviceOption"] == "VOICE"


# ── 17–20. LTE Prepaid — no X-IBM-Client-Id ──────────────────────────────────


@pytest.mark.asyncio
async def test_lte_apis_do_not_send_ibm_client_id():
    with respx.mock:
        route = respx.get(f"{LTE_BASE_URL}/subscriberStatus").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_lte_subscriber_status(PHONE, TOKEN)
    assert "X-IBM-Client-Id" not in route.calls[0].request.headers


@pytest.mark.asyncio
async def test_get_lte_wallet_detail_sends_lte_slt_number():
    with respx.mock:
        route = respx.get(f"{LTE_BASE_URL}/GetWalletDetail").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_lte_wallet_detail(PHONE, TOKEN)
    assert route.calls[0].request.url.params["LTESLTNumber"] == PHONE


@pytest.mark.asyncio
async def test_get_lte_free_unit_detail_hits_correct_endpoint():
    with respx.mock:
        route = respx.get(f"{LTE_BASE_URL}/getLTEFreeunitDetail").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_lte_free_unit_detail(PHONE, TOKEN)
    assert route.called


@pytest.mark.asyncio
async def test_get_reload_history_sends_date_params():
    with respx.mock:
        route = respx.get(f"{LTE_BASE_URL}/viewTransactionsHistory").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_reload_history(PHONE, "20230101", "20230601", TOKEN)
    params = route.calls[0].request.url.params
    assert params["fromDate"] == "20230101"
    assert params["toDate"] == "20230601"


# ── 21 & 22. LTE Package List / Add-Delete ────────────────────────────────────


@pytest.mark.asyncio
async def test_get_lte_prepaid_package_list_sends_package_type():
    with respx.mock:
        route = respx.get(f"{LTE_BASE_URL}/LTEPrepaidPackageList").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await get_lte_prepaid_package_list("Main Packages", TOKEN)
    assert route.calls[0].request.url.params["packageType"] == "Main Packages"


@pytest.mark.asyncio
async def test_lte_prepaid_add_delete_offer_is_post_with_correct_defaults():
    with respx.mock:
        route = respx.post(f"{LTE_BASE_URL}/LTEPrepaidAddDeleteOffer").mock(
            return_value=httpx.Response(200, json=OK)
        )
        await lte_prepaid_add_delete_offer(PHONE, "61000001", "SLT_Pre_SO", TOKEN)
    params = route.calls[0].request.url.params
    assert params["operationType"] == "ADD_OFFERING"
    assert params["channelName"] == "MY_SLT"
    assert params["channelSeq"] == "3"


# ── 23. Refresh Token ─────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_refresh_access_token_sends_form_data():
    with respx.mock:
        route = respx.post(f"{REFRESH_BASE_URL}/RefreshToken").mock(
            return_value=httpx.Response(200, json={"access_token": "new", "refresh_token": "new_r"})
        )
        await refresh_access_token(PHONE, "old_refresh_token")
    body = route.calls[0].request.content.decode()
    assert "UserName=" in body
    assert "RefreshToken=" in body


@pytest.mark.asyncio
async def test_refresh_access_token_sends_ibm_client_id_but_no_bearer():
    with respx.mock:
        route = respx.post(f"{REFRESH_BASE_URL}/RefreshToken").mock(
            return_value=httpx.Response(200, json={})
        )
        await refresh_access_token(PHONE, "old_refresh_token")
    headers = route.calls[0].request.headers
    assert headers.get("X-IBM-Client-Id") == X_IBM_CLIENT_ID
    assert "Authorization" not in headers
