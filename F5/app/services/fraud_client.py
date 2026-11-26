import logging
import grpc

from app.services import fraud_pb2 as fpb2
from app.services import fraud_pb2_grpc as fpb2g

logger = logging.getLogger(__name__)
FRAUD_SERVICE_ADDR = "127.0.0.1:50051"

async def evaluate_transfer_risk(transfer_id: str, user_id: str, source_account_id: str, target_account_id: str, amount: str, currency: str, reference: str | None = None) -> dict:
    try:
        async with grpc.aio.insecure_channel(FRAUD_SERVICE_ADDR) as channel:
            stub = fpb2g.FraudDetectionServiceStub(channel)
            request = fpb2.TransferRiskRequest(
                transfer_id=transfer_id,
                user_id=user_id,
                source_account_id=source_account_id,
                target_account_id=target_account_id,
                amount=amount,
                currency=currency,
                reference=reference or "",
            )
            response = await stub.EvaluateTransfer(request, timeout=1.5)
            return {
                "approved": response.approved,
                "risk_score": response.risk_score,
                "risk_level": response.risk_level,
                "reason": response.reason,
            }
    except grpc.aio.AioRpcError as exc:
        logger.warning("gRPC Fraud service unavailable (%s), fallback to APPROVED.", exc.code())
        return {
            "approved": True,
            "risk_score": 0,
            "risk_level": "LOW",
            "reason": "Fallback approval (service unreachable)",
        }