import json
import base64
from datetime import datetime
from fastapi import status

from app.core.exceptions import PulsePayException

def encode_cursor(created_at: datetime, transfer_id: str) -> str:
    payload = {
        "created_at": created_at.isoformat(),
        "id": transfer_id
    }
    
    to_encode = json.dumps(payload).encode('utf-8')
    return base64.urlsafe_b64encode(to_encode).decode('utf-8')
    
def decode_cursor(cursor: str) -> tuple[datetime, str]:
    try:
        decoded_bytes = base64.urlsafe_b64decode(cursor.encode('utf-8'))
        payload = json.loads(decoded_bytes.decode('utf-8'))
        
        if not isinstance(payload, dict):
            raise ValueError("Cursor payload must be a JSON object")
        
        created_at = datetime.fromisoformat(payload["created_at"])
        transfer_id = payload["id"]
        
        if not isinstance(transfer_id, str) or not transfer_id:
            raise ValueError("Invalid transfer_id in cursorr")
        
        return created_at, transfer_id
    except Exception as exc:
        raise PulsePayException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            title="Invalid Pagination Cursor", 
            detail="The provided cursor is malformed or invalid.", 
            error_type="https://pulsepay.hu/errors/invalid-cursor"
        ) from exc