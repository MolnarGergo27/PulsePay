import asyncio
import logging
import grpc
from decimal import Decimal, InvalidOperation

import app.services.fraud_pb2 as fpb2
import app.services.fraud_pb2_grpc as fpb2g

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

class FraudDetectionService(fpb2g.FraudDetectionServiceServicer):
    async def EvaluateTransfer(self, request, context):
        risk_score = 0
        reasons = []

        # 1. Amount check with Decimal
        try:
            amount = Decimal(str(request.amount))
            if amount >= Decimal("1000000.00"):
                risk_score += 60
                reasons.append("High transfer amount")
        except (InvalidOperation, TypeError, ValueError):
            logger.warning(f"Invalid amount format received: {request.amount}")
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, "Invalid amount format")

        # 2. Reference keyword check
        reference_lower = (request.reference or "").lower()
        if "crypto" in reference_lower or "offshore" in reference_lower:
            risk_score += 50
            reasons.append("High-risk reference keyword")

        # 3. Currency check
        if request.currency != "HUF":
            risk_score += 15
            reasons.append("Cross-currency transfer")

        # Risk score maximizing in 100
        risk_score = min(risk_score, 100)

        # Decision and risk level definition
        if risk_score >= 70:
            approved = False
            risk_level = "HIGH"
        elif 30 <= risk_score < 70:
            approved = True
            risk_level = "MEDIUM"
        else:
            approved = True
            risk_level = "LOW"

        logger.info(
            f"Transaction evaluated | Amount: {request.amount} {request.currency} | "
            f"Risk Score: {risk_score} | Level: {risk_level} | Approved: {approved}"
        )

        return fpb2.TransferRiskResponse(approved=approved, risk_score=risk_score, risk_level=risk_level, reason=", ".join(reasons) if reasons else "Passed all checks")


async def serve() -> None:
    server = grpc.aio.server()
    fpb2g.add_FraudDetectionServiceServicer_to_server(
        FraudDetectionService(), server
    )
    listen_addr = "127.0.0.1:50051"
    server.add_insecure_port(listen_addr)
    
    logger.info(f"gRPC Fraud Detection server started: {listen_addr}")
    await server.start()
    
    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        logger.info("Stopping server...")
        await server.stop(grace=5)


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        logger.info("Server stopped (KeyboardInterrupt).")