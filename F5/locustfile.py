from uuid import uuid4
from locust import HttpUser, task, between

class PulsePayUser(HttpUser):
    wait_time = between(0.2, 1.0)

    def on_start(self):
        response = self.client.post("/api/v1/auth/token", json={"username": "user_101", "password": "pass101"})
        if response.status_code == 200:
            token = response.json()["access_token"]
            self.headers = {"Authorization": f"Bearer {token}"}
        else:
            self.headers = {}

    @task(5)
    def list_accounts(self):
        self.client.get("/api/v1/accounts", headers=self.headers, name="/api/v1/accounts")

    @task(3)
    def list_transfers(self):
        self.client.get("/api/v1/transfers?limit=20", headers=self.headers, name="/api/v1/transfers")

    @task(1)
    def create_transfer(self):
        headers = {**self.headers, "Idempotency-Key": f"load-{uuid4().hex}"}
        with self.client.post(
            "/api/v1/transfers",
            headers=headers,
            json={
                "source_account_id": "acc_1",
                "target_account_id": "acc_2",
                "amount": "10.00",
                "currency": "HUF",
                "reference": "Locust load test",
            },
            name="/api/v1/transfers [POST]",
            catch_response=True,
        ) as resp:
            # 202 (accepted), 422 (if the 500k balance runs out) and 429 (Rate Limit) is also calculated behavior
            if resp.status_code in (202, 422, 429):
                resp.success()