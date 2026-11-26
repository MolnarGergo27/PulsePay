import logging
import re
from typing import Any

class SensitiveDataMaskingFilter(logging.Filter):
    BEARER_PATTERN = re.compile(r"Bearer\s+[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+\.[A-Za-z0-9\-_]+")
    SECRET_KEY_PATTERN = re.compile(r"(pp_(?:live|test)_|whsec_)[A-Za-z0-9_]+")
    IBAN_PATTERN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")
    PAN_PATTERN = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
    CVV_PATTERN = re.compile(r'(?i)("?cvv"?\s*[:=]\s*"?)\d{3,4}("?)')
    
    @staticmethod
    def _mask_iban(match: re.Match[str]) -> str:
        iban = match.group(0)
        masked_len = len(iban) - 8
        return f"{iban[:4]}{'*' * masked_len}{iban[-4:]}"

    @staticmethod
    def _mask_pan(match: re.Match[str]) -> str:
        raw = match.group(0)
        digits_only = re.sub(r"\D", "", raw)
        # Masks those card numbers where the digits are between 13 and 19 
        if not (13 <= len(digits_only) <= 19):
            return raw
        return f"****-****-****-{digits_only[-4:]}"

    def _mask_text(self, text: str) -> str:
        text = self.BEARER_PATTERN.sub("Bearer [REDACTED_TOKEN]", text)
        text = self.SECRET_KEY_PATTERN.sub(r"\1[REDACTED]", text)
        text = self.CVV_PATTERN.sub(r"\1***\2", text)
        text = self.IBAN_PATTERN.sub(self._mask_iban, text)
        text = self.PAN_PATTERN.sub(self._mask_pan, text)
        return text
    
    def _sanitize_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self._mask_text(value)
        if isinstance(value, dict):
            return {k: self._sanitize_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._sanitize_value(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self._sanitize_value(v) for v in value)
        return value
    
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._mask_text(record.msg)
        else:
            record.msg = self._sanitize_value(record.msg)
            
        if record.args:
            record.args = self._sanitize_value(record.args)
            
        return True
    
def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    
    masking_filter = SensitiveDataMaskingFilter()
    
    loggers = [logging.getLogger(), logging.getLogger("uvicorn"), logging.getLogger("uvicorn.access"), logging.getLogger("uvicorn.error")]
    
    for logger in loggers:
        for handler in logger.handlers:
            if masking_filter not in handler.filters:
                handler.addFilter(masking_filter)