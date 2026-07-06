from slt_mcp.config import (
    ACCOUNT_BASE_URL,
    BBVAS_BASE_URL,
    FAULT_BASE_URL,
    KB_API_SECRET,
    KB_API_URL,
    LTE_BASE_URL,
    MOBILE_BBVAS_BASE_URL,
    REFRESH_BASE_URL,
    X_IBM_CLIENT_ID,
)
from slt_mcp.http import http_client


def _auth_headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
        "X-IBM-Client-Id": X_IBM_CLIENT_ID,
    }


def _lte_headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
    }


# --- 05. GB Balance ---


async def get_gb_balance(subscriber_id: str, access_token: str) -> dict:
    """Get GB balance / usage summary for a subscriber."""
    async with http_client() as client:
        resp = await client.get(
            f"{BBVAS_BASE_URL}/UsageSummary",
            params={"subscriberID": subscriber_id},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 06.A. Get Extra GB Packages / 08. Show GB Prices (same endpoint) ---


async def get_extra_gb_packages(subscriber_id: str, package_name: str, access_token: str) -> dict:
    """Get available extra GB packages for a subscriber (also used for showing GB prices)."""
    async with http_client() as client:
        resp = await client.get(
            f"{BBVAS_BASE_URL}/GetExtraGBPackages",
            params={"subscriberID": subscriber_id, "packageName": package_name},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 06.B. Purchase Extra GB Postpaid ---


async def purchase_extra_gb_postpaid(
    subscriber_id: str,
    package_id: int,
    commit_user: str,
    access_token: str,
    channel: str = "CHATBOT",
) -> dict:
    """Purchase extra GB on postpaid. Get packageId from get_extra_gb_packages."""
    async with http_client() as client:
        resp = await client.post(
            f"{BBVAS_BASE_URL}/PurchaseExtraGBPostpaid",
            params={
                "subscriberID": subscriber_id,
                "packageId": package_id,
                "commitUser": commit_user,
                "channel": channel,
            },
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 07. Show Daily Usage ---


async def get_daily_usage(subscriber_id: str, bill_date: int, access_token: str) -> dict:
    """Get current month's daily usage. bill_date is the day of month (1-31)."""
    async with http_client() as client:
        resp = await client.get(
            f"{BBVAS_BASE_URL}/CurrentMonthsDailyUsage",
            params={"subscriberID": subscriber_id, "billDate": str(bill_date).zfill(2)},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 09. Last Bill Details & Bill History (Last 3 months) ---


async def get_bill_history(telephone_no: str, account_no: str, access_token: str) -> dict:
    """Get last bill details and bill history for the last 3 months."""
    async with http_client() as client:
        resp = await client.get(
            f"{ACCOUNT_BASE_URL}/BillHistoryRequestV2",
            params={"telephoneNo": telephone_no, "accountNo": account_no},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 10. Last Payment ---


async def get_last_payment(telephone_no: str, account_no: str, access_token: str) -> dict:
    """Get last payment information for the account."""
    async with http_client() as client:
        resp = await client.get(
            f"{ACCOUNT_BASE_URL}/BillPaymentRequestV2",
            params={"telephoneNo": telephone_no, "accountNo": account_no},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 11. VASDataBundlePackages ---


async def get_vas_data_bundle_packages(
    subscriber_id: str, package_name: str, access_token: str
) -> dict:
    """Get VAS data bundle packages (add-on packages) for a subscriber."""
    async with http_client() as client:
        resp = await client.get(
            f"{MOBILE_BBVAS_BASE_URL}/GetVASDataBundlePackages",
            params={"subscriberID": subscriber_id, "packageName": package_name},
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 12. AddVASDataBundlePostPaid ---


async def add_vas_data_bundle_postpaid(
    subscriber_id: str,
    package_id: int,
    access_token: str,
    commit_user: str = "CHATBOT",
    channel: str = "MOBILE",
) -> dict:
    """Add/subscribe a VAS data bundle package on postpaid.

    Get packageId from get_vas_data_bundle_packages.
    """
    async with http_client() as client:
        resp = await client.post(
            f"{MOBILE_BBVAS_BASE_URL}/AddVASDataBundlePostPaid",
            params={
                "subscriberID": subscriber_id,
                "packageId": package_id,
                "commitUser": commit_user,
                "channel": channel,
            },
            headers=_auth_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 13 & 14. GetServiceDetailRequest (Fibre/Copper and LTE Prepaid/Postpaid) ---


async def get_service_detail(telephone_no: str, access_token: str) -> dict:
    """
    Get service details for a customer (Fibre/Copper or LTE Prepaid/Postpaid).
    Returns account info, package, and list of voice/broadband/PeoTV services.
    """
    async with http_client() as client:
        resp = await client.post(
            f"{ACCOUNT_BASE_URL}/GetServiceDetailRequest",
            params={"telephoneNo": telephone_no},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        resp.raise_for_status()
        return resp.json()


# --- 15. ViewFaultList ---


async def view_fault_list(faulty_telephone_no: str, access_token: str) -> dict:
    """Get list of already logged faults for a telephone number."""
    async with http_client() as client:
        resp = await client.get(
            f"{FAULT_BASE_URL}/ViewFaultList",
            params={"faultyTelephoneNo": faulty_telephone_no},
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        resp.raise_for_status()
        return resp.json()


# --- 16. CreateFaultRequest ---


async def create_fault(
    service_id: str,
    faulty_telephone_no: str,
    service_option: str,
    access_token: str,
    contact_no: str = "",
    cli: str = "",
    nature_of_fault: str = "",
    test_observation: str = "",
    source: str = "OMINI",
) -> dict:
    """
    Create a fault/complaint request.

    service_option: BB (Broadband), VOICE (Voice), PEOTV (PeoTV), EMAIL/OTHER (Other).
    Get service_id from get_service_detail response:
      Voice -> listofVoiceService, BB -> listofBBSService, PeoTV -> listofPEOService.
    """
    async with http_client() as client:
        resp = await client.post(
            f"{FAULT_BASE_URL}/CreateFaultRequestV2",
            params={
                "serviceID": service_id,
                "faultyTelephoneNo": faulty_telephone_no,
                "serviceOption": service_option,
                "contactNo": contact_no,
                "CLI": cli,
                "Source": source,
                "natureOfFault": nature_of_fault,
                "testObservation": test_observation,
            },
            headers={"Authorization": f"Bearer {access_token}"},
        )
        resp.raise_for_status()
        return resp.json()


# --- 17. LTEPrepaid/subscriberStatus ---


async def get_lte_subscriber_status(lte_slt_number: str, access_token: str) -> dict:
    """
    Get LTE prepaid subscriber status.
    Status: 1=Idle, 2=Active, 3=Suspended, 4=Disable, 5=Pool.
    """
    async with http_client() as client:
        resp = await client.get(
            f"{LTE_BASE_URL}/subscriberStatus",
            params={"LTESLTNumber": lte_slt_number},
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 18. LTEPrepaid/GetWalletDetail ---


async def get_lte_wallet_detail(lte_slt_number: str, access_token: str) -> dict:
    """
    Get LTE prepaid wallet/balance details.
    Note: totalAmount is in cents — divide by 100 to display in LKR.
    """
    async with http_client() as client:
        resp = await client.get(
            f"{LTE_BASE_URL}/GetWalletDetail",
            params={"LTESLTNumber": lte_slt_number},
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 19. getLTEFreeunitDetail ---


async def get_lte_free_unit_detail(lte_slt_number: str, access_token: str) -> dict:
    """Get packages and add-ons purchased by a prepaid customer."""
    async with http_client() as client:
        resp = await client.get(
            f"{LTE_BASE_URL}/getLTEFreeunitDetail",
            params={"LTESLTNumber": lte_slt_number},
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 20. viewTransactionsHistory ---


async def get_reload_history(
    lte_slt_number: str,
    from_date: str,
    to_date: str,
    access_token: str,
) -> dict:
    """
    Get LTE prepaid reload/transaction history.
    from_date and to_date format: YYYYMMDD (e.g. "20230101").
    Only 1 month of prior data is available. Check statusCode==1001 for success.
    """
    async with http_client() as client:
        resp = await client.get(
            f"{LTE_BASE_URL}/viewTransactionsHistory",
            params={
                "LTESLTNumber": lte_slt_number,
                "fromDate": from_date,
                "toDate": to_date,
            },
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 21. LTEPrepaidPackageList ---


async def get_lte_prepaid_package_list(package_type: str, access_token: str) -> dict:
    """
    Get LTE prepaid main packages or add-on list.
    package_type: "Main Packages" or "Add-ons".
    Returns PACKAGE_ID, OFFERING_ID, OFFERING_NAME needed for add/delete offer.
    """
    async with http_client() as client:
        resp = await client.get(
            f"{LTE_BASE_URL}/LTEPrepaidPackageList",
            params={"packageType": package_type},
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 22. LTEPrepaidAddDeleteOffer ---


async def lte_prepaid_add_delete_offer(
    lte_slt_number: str,
    product_id: str,
    offer_name: str,
    access_token: str,
    operation_type: str = "ADD_OFFERING",
    channel_name: str = "MY_SLT",
    channel_seq: int = 3,
) -> dict:
    """
    Subscribe or unsubscribe a prepaid package/add-on.
    Get product_id (OFFERING_ID) and offer_name (OFFERING_NAME) from get_lte_prepaid_package_list.
    Verify customer is Active (API 17) and has sufficient balance (API 18) before calling.
    """
    async with http_client() as client:
        resp = await client.post(
            f"{LTE_BASE_URL}/LTEPrepaidAddDeleteOffer",
            params={
                "LTESLTNumber": lte_slt_number,
                "productId": product_id,
                "offerName": offer_name,
                "operationType": operation_type,
                "channelName": channel_name,
                "channelSeq": channel_seq,
            },
            headers=_lte_headers(access_token),
        )
        resp.raise_for_status()
        return resp.json()


# --- 23. Refresh Token ---


async def refresh_access_token(username: str, refresh_token: str) -> dict:
    """
    Refresh the access token using the refresh token from the initial authentication.
    Returns new access_token, refresh_token, expires_in, etc.
    """
    async with http_client() as client:
        resp = await client.post(
            f"{REFRESH_BASE_URL}/RefreshToken",
            data={"UserName": username, "RefreshToken": refresh_token},
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-IBM-Client-Id": X_IBM_CLIENT_ID,
            },
        )
        resp.raise_for_status()
        return resp.json()


# --- 24. Knowledge Base Search ---


async def search_knowledge_base(query: str, top_k: int = 3) -> dict:
    """
    Search the SLT knowledge base for information about packages, services, and other SLT topics.
    """
    async with http_client() as client:
        resp = await client.post(
            KB_API_URL,
            json={"query": query, "top_k": top_k},
            headers={
                "x-auth-secret": KB_API_SECRET,
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        return resp.json()


# --- 25. Package Upgrade Comparison ---


async def get_package_upgrade_options(
    current_package_name: str,
    current_price: float,
    top_k: int = 5,
) -> dict:
    """
    Find upgrade options for a customer's current package via the knowledge base.

    The knowledge base only returns unstructured text chunks (no structured
    price field per package), so this embeds the current package name and
    price into the search query and pairs the results with an explicit
    instruction to only recommend packages priced higher than current_price.
    """
    query = (
        f"Packages priced higher than {current_price} LKR, as an upgrade "
        f"from the '{current_package_name}' package"
    )
    kb_result = await search_knowledge_base(query, top_k)
    return {
        "current_package": {
            "name": current_package_name,
            "price": current_price,
        },
        "instruction": (
            f"Only recommend packages whose price is strictly higher than "
            f"{current_price} LKR (the customer's current package price). "
            "Never recommend a package priced the same as or lower than the "
            "current one — verify the price of each candidate before "
            "suggesting it."
        ),
        **kb_result,
    }
