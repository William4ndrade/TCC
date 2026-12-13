from typing import Generator, Iterator


THINK_START = "<think>"
THINK_END = "</think>"


def filter_think_stream(token_stream: Iterator[str]) -> Generator[str, None, None]:
    state = "NORMAL"
    buffer = ""

    for content in token_stream:
        if not content:
            continue
        buffer += content

        while buffer:
            if state == "NORMAL":
                idx = buffer.find(THINK_START)
                if idx != -1:
                    yield buffer[:idx]
                    buffer = buffer[idx + len(THINK_START):]
                    state = "THINKING"
                    continue


                partial = False
                for i in range(1, len(THINK_START)):
                    suffix = buffer[-i:]
                    if THINK_START.startswith(suffix):
                        yield buffer[:-i]
                        buffer = suffix
                        partial = True
                        break
                if partial:
                    break
                yield buffer
                buffer = ""

            else:
                idx = buffer.find(THINK_END)
                if idx != -1:
                    buffer = buffer[idx + len(THINK_END):]
                    state = "NORMAL"
                    continue

                partial = False
                for i in range(1, len(THINK_END)):
                    suffix = buffer[-i:]
                    if THINK_END.startswith(suffix):
                        buffer = suffix
                        partial = True
                        break
                if partial:
                    break
                buffer = ""

    if state == "NORMAL" and buffer:
        yield buffer
