from functools import lru_cache
from typing import Dict, List


DEFAULT_DEEPSEEK_TOKENIZER = "deepseek-ai/DeepSeek-V3"


@lru_cache(maxsize=2)
def _load_tokenizer(model_name: str):
    try:
        from transformers import AutoTokenizer
    except ImportError as exc:
        raise RuntimeError(
            "Token counting requires the optional 'transformers' package."
        ) from exc

    return AutoTokenizer.from_pretrained(model_name, trust_remote_code=False)


class DeepSeekTokenCalculator:
    def __init__(self, model_name: str = DEFAULT_DEEPSEEK_TOKENIZER):
        self.model_name = model_name
        self.tokenizer = _load_tokenizer(model_name)
        self.last_count_method = "tokenizer"

    def count_string_tokens(self, text: str) -> int:
        if not text:
            return 0
        return len(self.tokenizer.encode(text))

    def count_message_payload_tokens(self, messages: List[Dict[str, str]]) -> int:
        try:
            prompt = self.tokenizer.apply_chat_template(
                messages,
                tokenize=False,
                add_generation_prompt=True,
            )
            self.last_count_method = "chat template"
            return len(self.tokenizer.encode(prompt))
        except (AttributeError, TypeError, ValueError, NotImplementedError):
            self.last_count_method = "fallback estimate"
            token_count = 2
            for message in messages:
                token_count += 4
                for value in message.values():
                    token_count += self.count_string_tokens(str(value))
            return token_count
