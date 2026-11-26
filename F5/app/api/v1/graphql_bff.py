import strawberry
from decimal import Decimal
from strawberry.fastapi import GraphQLRouter
from strawberry.types import Info
from fastapi import Request, HTTPException, status

from app.core.security import decode_access_token, CurrentPrincipal
from app.services.store import store


@strawberry.type
class TransferItem:
    id: str
    status: str
    source_account_id: str
    target_account_id: str
    amount: str
    currency: str
    reference: str | None
    created_at: str


@strawberry.type
class AccountItem:
    id: str
    iban: str
    currency: str
    available_balance: str
    reserved_balance: str
    total_balance: str


@strawberry.type
class UserDashboard:
    user_id: str
    role: str
    accounts: list[AccountItem]
    recent_transfers: list[TransferItem]


async def get_context(request: Request) -> dict[str, CurrentPrincipal]:
    """
    Reads and validates the bearer token -> response with CurrentPrincipal isntance in GraphQL context
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid Authorization header", headers={"WWW-Authenticate": "Bearer"})

    token = auth_header.removeprefix("Bearer ").strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Empty bearer token", headers={"WWW-Authenticate": "Bearer"})

    try:
        # A decode_access_token responses with CurrentPrincipal object
        principal = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return {"current": principal}


@strawberry.type
class Query:
    @strawberry.field
    def dashboard(self, info: Info, recent_limit: int = 5) -> UserDashboard:
        """
        Aggregated BFF query with BOLA-security: only logged-in users can see their own accounts & transfers.
        """
        current: dict | None = info.context.get("current")
        if not current:
            raise PermissionError("Authentication required")

        principal_id = str(current["sub"])
        role_value = str(current["role"])

        # 1. BOLA-security: filter accounts
        if role_value == "ADMIN":
            user_accounts = list(store.accounts.values())
        else:
            user_accounts = [acc for acc in store.accounts.values() if acc.get("owner_id") == principal_id]

        account_items: list[AccountItem] = []
        owned_account_ids: set[str] = set()

        for acc in user_accounts:
            acc_id = str(acc["id"])
            owned_account_ids.add(acc_id)
            avail = Decimal(str(acc["available_balance"]))
            res = Decimal(str(acc["reserved_balance"]))
            total = avail + res

            account_items.append(
                AccountItem(
                    id=acc_id,
                    iban=str(acc["iban"]),
                    currency=str(acc["currency"]),
                    available_balance=f"{avail:.2f}",
                    reserved_balance=f"{res:.2f}",
                    total_balance=f"{total:.2f}",
                )
            )

        # 2. BOLA-security: filter transfers
        if role_value == "ADMIN":
            relevant_transfers = list(store.transfers.values())
        else:
            relevant_transfers = [
                tx for tx in store.transfers.values()
                if tx["source_account_id"] in owned_account_ids
                or tx["target_account_id"] in owned_account_ids
            ]

        relevant_transfers.sort(key=lambda tx: (tx["created_at"], tx["id"]), reverse=True)
        limited_transfers = relevant_transfers[: max(0, recent_limit)]

        transfer_items = [
            TransferItem(
                id=str(tx["id"]),
                status=str(tx["status"]),
                source_account_id=str(tx["source_account_id"]),
                target_account_id=str(tx["target_account_id"]),
                amount=f"{Decimal(str(tx['amount'])):.2f}",
                currency=str(tx["currency"]),
                reference=tx.get("reference"),
                created_at=(
                    tx["created_at"].isoformat()
                    if hasattr(tx["created_at"], "isoformat")
                    else str(tx["created_at"])
                ),
            )
            for tx in limited_transfers
        ]

        return UserDashboard(user_id=principal_id, role=role_value, accounts=account_items, recent_transfers=transfer_items)
    
schema = strawberry.Schema(query=Query)

graphql_router = GraphQLRouter(schema=schema, context_getter=get_context)