from providers.think_filter import filter_think_stream


def _run(tokens):
    return "".join(filter_think_stream(iter(tokens)))


def test_passthrough_without_think():
    assert _run(["olá ", "mundo"]) == "olá mundo"


def test_strips_think_block():
    tokens = ["Antes <think>rac", "iocínio</think> Depois"]
    assert _run(tokens) == "Antes  Depois"


def test_strips_think_block_split_across_chunks():

    tokens = ["A<thi", "nk>escondido</think>B"]
    assert _run(tokens) == "AB"


def test_strips_think_block_split_close_tag():

    tokens = ["<think>interno</thi", "nk>visível"]
    assert _run(tokens) == "visível"


def test_multiple_think_blocks():
    tokens = ["A<think>1</think>B<think>2</think>C"]
    assert _run(tokens) == "ABC"


def test_empty_input():
    assert _run([]) == ""
    assert _run(["", ""]) == ""
