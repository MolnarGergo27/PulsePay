import hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

class InMemoryStore:
    def __init__(self) -> None:
        self.accounts: dict[str, dict[str, Any]] = {}
        self.transfers: dict[str, dict[str, Any]] = {}
        self.rates: dict[str, Decimal] = {
            "EUR_HUF": Decimal("405.50"),
            "HUF_EUR": Decimal("0.002466"),
            "USD_HUF": Decimal("372.10"),
            "HUF_USD": Decimal("0.002687"),
            "EUR_USD": Decimal("1.09"),
            "USD_EUR": Decimal("0.9174"),
        }
        self.users: dict[str, dict[str, Any]] = {}
        self.api_keys: dict[str, dict[str, Any]] = {}
        self.idempotency_records: dict[str, dict[str, Any]] = {}
        self.webhooks: dict[str, dict[str, Any]] = {}
        self._seed_data()

    @staticmethod
    def hash_secret(raw: str) -> str:
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _seed_data(self) -> None:
        base_time = datetime(2026, 11, 22, 10, 0, 0, tzinfo=timezone.utc)

        seed_accounts = [
            {
                "id": "acc_1",
                "owner_id": "user_101",
                "iban": "HU42117730161111101800000000",
                "currency": "HUF",
                "available_balance": Decimal("500000.00"),
                "reserved_balance": Decimal("0.00"),
                "updated_at": base_time,
            },
            {
                "id": "acc_2",
                "owner_id": "user_102",
                "iban": "HU18117730161111202900000000",
                "currency": "HUF",
                "available_balance": Decimal("150000.00"),
                "reserved_balance": Decimal("25000.00"),
                "updated_at": base_time,
            },
            {
                "id": "acc_3",
                "owner_id": "user_101",
                "iban": "DE89370400440532013000",
                "currency": "EUR",
                "available_balance": Decimal("2500.00"),
                "reserved_balance": Decimal("0.00"),
                "updated_at": base_time,
            },
            {
                "id": "acc_merchant",
                "owner_id": "merchant_1",
                "iban": "HU88117730161111999900000000",
                "currency": "HUF",
                "available_balance": Decimal("2000000.00"),
                "reserved_balance": Decimal("0.00"),
                "updated_at": base_time
            }
        ]

        seed_users = [
            {
                "username": "user_101",
                "password_hash": self.hash_secret("pass101"),
                "role": "USER",
            },
            {
                "username": "user_102",
                "password_hash": self.hash_secret("pass102"),
                "role": "USER",
            },
            {
                "username": "admin_1",
                "password_hash": self.hash_secret("adminpass"),
                "role": "ADMIN",
            },
        ]

        seed_api_keys = {
            self.hash_secret("pp_test_merchant_key_123"): {
                "principal_id": "merchant_1",
                "role": "MERCHANT",
                "name": "Default Merchant Key",
                "is_active": True,
            }
        }

        for user in seed_users:
            self.users[user["username"]] = user

        for acc in seed_accounts:
            self.accounts[acc["id"]] = acc

        self.api_keys.update(seed_api_keys)

        # 7 sample transactions, 1-1 minute delay (TransferResponse)
        for i in range(1, 8):
            tx_id = f"tr_{i:03d}"
            created_at = base_time + timedelta(minutes=i)
            is_fx = i % 3 == 0

            self.transfers[tx_id] = {
                "id": tx_id,
                "status": "COMPLETED",
                "source_account_id": "acc_1",
                "target_account_id": "acc_3" if is_fx else "acc_2",
                "amount": Decimal("10000.00") * i,
                "currency": "HUF",
                "reference": f"Minta utalás #{i}",
                "client_reference_id": f"seed-ref-{i:03d}",
                "created_at": created_at,
            }


store = InMemoryStore()