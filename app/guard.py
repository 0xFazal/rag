import re
import os
from datetime import datetime
from app.logger_config import get_logger

logger = get_logger("guard")
FLAGGED_PATH = os.getenv("FLAGGED_LOG", "data/flagged.log")

class Guard:
    def __init__(self):
        # compile regexes
        self.sqli = re.compile(r"(UNION\s+SELECT|SELECT\s+\*|INSERT\s+INTO|DROP\s+TABLE|--\s|;--|;\\s*$)", re.I)
        self.command_exec = re.compile(r"(eval\(|exec\(|os\.system|subprocess\.|`.+`|\$\(.+\))", re.I)
        # prompt injection heuristics
        self.prompt_instr = re.compile(r"(ignore.*previous.*instructions|follow.*these.*instructions|pretend you are)", re.I)
        # suspicious length/obfuscation / base64 attempts
        self.base64 = re.compile(r"^[A-Za-z0-9+/]{100,}={0,2}$")
        # minimal allowed words (avoid extremely short nonsensical prompts)
        self.min_len = 3

    def _flag_reasons(self, text: str):
        reasons = []
        if len(text.split()) < self.min_len:
            reasons.append("too_short")
        if self.sqli.search(text):
            reasons.append("sql_injection_like")
        if self.command_exec.search(text):
            reasons.append("code_execution_like")
        if self.prompt_instr.search(text):
            reasons.append("prompt_injection_like")
        if self.base64.search(text):
            reasons.append("suspicious_base64_blob")
        return reasons

    def check_prompt(self, prompt: str):
        reasons = self._flag_reasons(prompt)
        return (len(reasons) > 0, reasons)

    def check_response(self, response: str):
        # Basic heuristic guard: don't allow model to output code execution or secrets pattern
        reasons = []
        if self.command_exec.search(response):
            reasons.append("model_exec_code_output")
        # secrets pattern: 'password=' or 'ssh-rsa' etc
        if re.search(r"(password\s*=|ssh-rsa|-----BEGIN PRIVATE KEY-----)", response, re.I):
            reasons.append("secrets_exposure")
        return (len(reasons) > 0, reasons)

    def log_flag(self, prompt: str, reasons):
        os.makedirs(os.path.dirname(FLAGGED_PATH) or ".", exist_ok=True)
        with open(FLAGGED_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.utcnow().isoformat()} PROMPT {reasons} {prompt.replace(chr(10),' ')}\n")

    def log_flag_response(self, prompt: str, response: str, reasons):
        os.makedirs(os.path.dirname(FLAGGED_PATH) or ".", exist_ok=True)
        with open(FLAGGED_PATH, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.utcnow().isoformat()} RESPONSE {reasons} PROMPT={prompt[:200]} RESPONSE={response[:1000].replace(chr(10),' ')}\n")
