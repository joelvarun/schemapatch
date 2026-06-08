"""Syntax-level JSON repair for common LLM output corruption patterns."""

import re


class SyntaxRepairer:
    """Fixes structural JSON syntax errors without requiring a schema.

    Handles LLM-specific corruption: markdown fences, commentary wrapping,
    truncation, trailing commas, quote issues, and broken escapes.
    """

    def repair(self, text: str) -> str:
        """Apply all syntax repairs in sequence."""
        text = self._extract_json_block(text)
        text = self._fix_single_quotes(text)
        text = self._fix_unquoted_keys(text)
        text = self._fix_trailing_commas(text)
        text = self._fix_broken_escapes(text)
        text = self._fix_literal_strings(text)
        text = self._fix_truncation(text)
        return text

    def _extract_json_block(self, text: str) -> str:
        """Remove markdown code fences and surrounding commentary."""
        text = text.strip()

        # Extract from ```json ... ``` or ``` ... ``` blocks
        fence_match = re.search(
            r"```(?:json)?\s*\n?(.*?)(?:```|$)", text, re.DOTALL
        )
        if fence_match:
            text = fence_match.group(1).strip()

        # If there is leading/trailing non-JSON text, find the JSON root
        if text and text[0] not in "{[":
            obj_start = text.find("{")
            arr_start = text.find("[")
            candidates = [i for i in (obj_start, arr_start) if i >= 0]
            if candidates:
                text = text[min(candidates):]

        # Strip trailing non-JSON text after the last } or ]
        last_brace = text.rfind("}")
        last_bracket = text.rfind("]")
        last_close = max(last_brace, last_bracket)
        if last_close >= 0 and last_close < len(text) - 1:
            trailing = text[last_close + 1:].strip()
            # Only strip if the trailing text looks like commentary
            if trailing and not trailing[0] in ",}]":
                text = text[:last_close + 1]

        return text

    def _fix_single_quotes(self, text: str) -> str:
        """Replace single-quoted strings with double-quoted strings."""
        result = []
        i = 0
        in_double = False
        in_single = False

        while i < len(text):
            ch = text[i]

            if ch == "\\" and i + 1 < len(text) and (in_double or in_single):
                result.append(ch)
                result.append(text[i + 1])
                i += 2
                continue

            if ch == '"' and not in_single:
                in_double = not in_double
                result.append(ch)
            elif ch == "'" and not in_double:
                if in_single:
                    in_single = False
                    result.append('"')
                else:
                    in_single = True
                    result.append('"')
            else:
                # Escape unescaped double quotes inside single-quoted regions
                if in_single and ch == '"':
                    result.append('\\"')
                else:
                    result.append(ch)

            i += 1

        return "".join(result)

    def _fix_unquoted_keys(self, text: str) -> str:
        """Add double quotes around unquoted object keys."""
        # Match unquoted keys: identifier followed by colon, not inside a string
        pattern = r'(?<=[\{,\n])\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*:'
        return re.sub(pattern, r' "\1":', text)

    def _fix_trailing_commas(self, text: str) -> str:
        """Remove trailing commas before closing braces/brackets."""
        # ,} or ,] with optional whitespace
        text = re.sub(r",\s*([}\]])", r"\1", text)
        return text

    def _fix_broken_escapes(self, text: str) -> str:
        """Fix common escape sequence errors in JSON strings."""
        # Fix invalid escape sequences: \' -> '  (JSON doesn't use \')
        # Only apply inside strings
        result = []
        i = 0
        in_string = False

        while i < len(text):
            ch = text[i]

            if ch == '"' and (i == 0 or text[i - 1] != "\\"):
                in_string = not in_string
                result.append(ch)
                i += 1
                continue

            if in_string and ch == "\\" and i + 1 < len(text):
                next_ch = text[i + 1]
                # Valid JSON escapes: " \ / b f n r t u
                if next_ch in '"\\/bfnrtu':
                    result.append(ch)
                    result.append(next_ch)
                    i += 2
                elif next_ch == "'":
                    # \' is not valid JSON, just use '
                    result.append("'")
                    i += 2
                else:
                    # Unknown escape, keep the character but drop the backslash
                    result.append(next_ch)
                    i += 2
            else:
                result.append(ch)
                i += 1

        return "".join(result)

    def _fix_literal_strings(self, text: str) -> str:
        """Fix unquoted literal values that should be JSON primitives."""
        # Fix None -> null, True -> true, False -> false (Python literals in JSON)
        text = re.sub(r'\bNone\b', 'null', text)
        text = re.sub(r'\bTrue\b', 'true', text)
        text = re.sub(r'\bFalse\b', 'false', text)
        return text

    def _fix_truncation(self, text: str) -> str:
        """Close unclosed strings, objects, and arrays from truncated output."""
        if not text:
            return "{}"

        # Track structural state
        in_string = False
        stack = []  # track open braces/brackets
        i = 0

        while i < len(text):
            ch = text[i]

            if ch == "\\" and in_string and i + 1 < len(text):
                i += 2
                continue

            if ch == '"':
                in_string = not in_string
            elif not in_string:
                if ch in "{[":
                    stack.append(ch)
                elif ch == "}" and stack and stack[-1] == "{":
                    stack.pop()
                elif ch == "]" and stack and stack[-1] == "[":
                    stack.pop()

            i += 1

        result = text

        # Close unclosed string
        if in_string:
            result += '"'

        # Remove any trailing comma after closing the string
        result = re.sub(r",\s*$", "", result)

        # Close unclosed structures in reverse order
        for opener in reversed(stack):
            if opener == "{":
                result += "}"
            else:
                result += "]"

        return result
