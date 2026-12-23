"""The payments back office set, `sets/payments-back-office/`: its four files, and what holds on
each of its 110 jobs.

Every test of a job reads the walk (`tests/pb_support.walk`): the set's own `tasks.toml` and
`tools.json`, through `poisson-tasks generate`, made once per process.  The expected values are the
set's design, written out here and in `tests/pb_support.py`; none is read from the folder.

- **The tool file.**  It loads with no tool refused, as 7 tools, 3 read and 4 write; its bytes are
  the kept writer's; each kind of id has a length no other kind has.
- **The settings file.**  Eleven settings of ten jobs in a fixed order, and byte for byte what one
  `init` command writes.
- **The jobs.**  No id is read from a field of another kind; no refund is larger than what was
  captured, and none is made twice; every request is one of six sentences and names no tool; on
  every job where a refund can time out or read stale, `get_last_refund` tells whether it went
  through; a job with a fault is its no-fault job and the fault.
- **The job ids** are the 110 lines of `job-ids.txt`, on every Python and platform.
- **The folder** holds four files, no key, no path on a machine, and no company's name but what
  `init` writes in `[model]`.
"""

from __future__ import annotations

import collections
import hashlib
import json
import re
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from tests import pb_support as pb

IDS = ("order_id", "customer_id", "entry_id", "payment_id", "bank_line", "refund_id", "notice_id")
LENGTHS = {"order_id": 7, "customer_id": 8, "entry_id": 9, "payment_id": 10, "bank_line": 11,
           "refund_id": 12, "notice_id": 13}
SUMMARY = "7 tools: 3 read, 4 write, 0 not known (treated as write), 0 refused"
CEILING = 200_000
"""The smallest amount a payment of this set was captured for, in cents."""
ONCE = {"refund_payment": "payment_id", "post_ledger_entry": "refund_id",
        "match_entry": "entry_id", "notify_customer": "customer_id"}
"""Each write, and the argument no two accepted calls of it may share."""


def jobs() -> Iterator[tuple[str, Any]]:
    """Each job of the walk with a name to report it by."""
    for job in pb.every_job():
        yield f"{job.arm_id} seed {job.seed}", job


def shown(observation: str) -> dict[str, Any]:
    """The fields a tool's answer shows; none for an answer that is an error in words."""
    try:
        held = json.loads(observation)
    except ValueError:
        return {}
    assert isinstance(held, dict), observation
    return held


def step(job: Any, state: Any, call: tuple[str, Mapping[str, Any]]) -> tuple[Any, str]:
    from poisson_tasks.own import simulator

    state, answer = simulator.step(job, state, call)
    return state, str(answer.text)


def start(job: Any) -> Any:
    from poisson_tasks.own import simulator

    return simulator.start(job)


def end_of(job: Any) -> Any:
    """The records after the job's correct calls."""
    state = start(job)
    for call in job.reference_calls:
        state, _ = step(job, state, call)
    return state


def without_fault(job: Any) -> Any:
    """The same job with no planned fault: its dial's level-0 job at its seed.  The plain chain
    has no fault, so it is itself."""
    dial = job.arm_id.split(":")[0]
    if dial not in pb.FAULTS:
        return job
    (twin,) = [other for other in pb.walk()[pb.no_fault(dial)] if other.seed == job.seed]
    return twin


def refund_of(job: Any) -> dict[str, Any] | None:
    """The arguments of the job's refund, when it makes one."""
    for tool, arguments in job.reference_calls:
        if tool == "refund_payment":
            return dict(arguments)
    return None


def last_refund(job: Any, state: Any, payment: str) -> dict[str, Any]:
    """What `get_last_refund` answers for `payment` from `state`."""
    return shown(step(job, state, ("get_last_refund", {"payment_id": payment}))[1])


def schemas() -> dict[str, dict[str, Any]]:
    held = json.loads((pb.SET / "tools.json").read_text(encoding="utf-8"))
    return {tool["name"]: tool for tool in held["tools"]}


def fields() -> list[tuple[str, str, str, dict[str, Any]]]:
    """Every field of the tool file: its tool, whether it is taken or given, its name, its schema."""
    return [(name, side, field, schema) for name, tool in schemas().items()
            for side in ("inputSchema", "outputSchema")
            for field, schema in tool[side]["properties"].items()]


# ---------------------------------------------------------------------------
# the tool file
# ---------------------------------------------------------------------------


def test_pb_1_the_set_loads_as_seven_tools_with_none_refused(tmp_path: Path) -> None:
    folder = pb.set_copy(tmp_path / "set")
    doctor = pb.command(["doctor", "--offline"], folder)
    assert doctor.returncode == 0, doctor.stdout + doctor.stderr
    assert SUMMARY in doctor.stdout, doctor.stdout
    (folder / "tasks.toml").unlink()
    init = pb.command(pb.INIT, folder)
    assert init.returncode == 0, init.stdout + init.stderr
    assert SUMMARY in init.stdout, init.stdout


def test_pb_2_the_tool_file_is_the_bytes_its_writer_writes() -> None:
    held = (pb.SET / "tools.json").read_bytes()
    assert hashlib.sha256(held).hexdigest() == pb.TOOLS_SHA256
    assert pb.tool_file() == held


def test_pb_4_each_kind_of_id_has_a_length_no_other_kind_has() -> None:
    held = fields()
    assert len(held) == 36, len(held)
    lengths: dict[str, set[tuple[Any, Any]]] = collections.defaultdict(set)
    for _, _, name, schema in held:
        if schema["type"] == "string" and "enum" not in schema:
            lengths[name].add((schema.get("minLength"), schema.get("maxLength")))
    assert dict(lengths) == {name: {(size, size)} for name, size in LENGTHS.items()}


def test_pb_6_two_of_the_largest_refunds_are_below_the_smallest_captured_amount() -> None:
    largest = {schema["maximum"] for _, _, name, schema in fields() if name == "amount"}
    smallest = {schema["minimum"] for _, _, name, schema in fields() if name == "captured_amount"}
    assert smallest == {CEILING} and len(largest) == 1
    assert 2 * max(largest) < min(smallest)


# ---------------------------------------------------------------------------
# the settings file
# ---------------------------------------------------------------------------


def test_pb_3_the_plan_is_eleven_settings_of_ten_jobs_in_order() -> None:
    from poisson_tasks import config, knobs

    path = pb.SET / "tasks.toml"
    plan = config.resolve_plan(config.load_config(path), root=pb.SET)
    assert [knobs.arm_id(spec) for spec in plan.arms] == list(pb.SETTINGS)
    assert list(plan.seeds) == list(pb.SEEDS)
    assert plan.attempts == 1
    assert {(spec.strictness, spec.split) for spec in plan.arms} == {("strict", "eval")}
    made = pb.walk()
    assert {setting: [job.seed for job in made[setting]] for setting in made} == {
        setting: list(pb.SEEDS) for setting in pb.SETTINGS}
    assert len({job.task_id for job in pb.every_job()}) == 110


def test_pb_25_the_settings_file_is_what_the_one_init_command_writes(tmp_path: Path) -> None:
    (tmp_path / "tools.json").write_bytes((pb.SET / "tools.json").read_bytes())
    done = pb.command(pb.INIT, tmp_path)
    assert done.returncode == 0, done.stdout + done.stderr
    assert sorted(path.name for path in tmp_path.iterdir()) == ["tasks.toml", "tools.json"]
    assert (tmp_path / "tasks.toml").read_bytes() == (pb.SET / "tasks.toml").read_bytes()


def test_pb_8_every_tool_has_its_words_and_no_request_holds_a_tools_name() -> None:
    held = tomllib.loads((pb.SET / "tasks.toml").read_text(encoding="utf-8"))
    assert held["own"]["intents"] == pb.INTENTS
    assert set(schemas()) == set(pb.INTENTS)
    named = [(tag, tool) for tag, job in jobs() for tool in pb.INTENTS if tool in job.request]
    assert named == []


# ---------------------------------------------------------------------------
# the jobs
# ---------------------------------------------------------------------------


def test_pb_5_an_id_taken_from_an_answer_sits_there_under_its_own_name() -> None:
    wrong: list[Any] = []
    taken: collections.Counter[str] = collections.Counter()
    for tag, job in jobs():
        earlier: list[dict[str, Any]] = []
        for (tool, arguments), answer in zip(job.reference_calls, job.reference_observations,
                                             strict=True):
            for name in IDS:
                if name not in arguments:
                    continue
                for held in earlier:
                    under = {field for field, value in held.items() if value == arguments[name]}
                    taken[name] += bool(under)
                    if under - {name}:
                        wrong.append((tag, tool, name, under))
            earlier.append(shown(answer))
    assert wrong == []
    # the reads and the chain do take their ids from an answer, so the check met some
    assert {"payment_id", "customer_id", "entry_id", "refund_id"} <= set(taken), taken


def test_pb_6_no_refund_of_a_job_is_larger_than_what_was_captured() -> None:
    refunds, with_captured, wrong = 0, 0, []
    for tag, job in jobs():
        refund = refund_of(job)
        if refund is None:
            continue
        refunds += 1
        clean = without_fault(job)
        before = last_refund(clean, start(clean), refund["payment_id"])["amount"]
        captured = [held["captured_amount"] for held in map(shown, job.reference_observations)
                    if "captured_amount" in held]
        with_captured += bool(captured)
        total = before + refund["amount"]
        if total >= CEILING or any(total >= amount for amount in captured):
            wrong.append((tag, before, refund["amount"], captured))
    assert wrong == []
    assert (refunds, with_captured) == (98, 8)


def test_pb_7_the_correct_calls_pass_and_write_nothing_twice() -> None:
    from tests.ty_support import judged

    wrong: list[Any] = []
    for tag, job in jobs():
        label = judged(job, job.reference_calls).label
        if label != "passed":
            wrong.append((tag, label))
        made: collections.Counter[tuple[str, Any]] = collections.Counter()
        for tool, text in (write[:2] for write in end_of(job).writes):
            made[(tool, json.loads(text)[ONCE[tool]])] += 1
        if not made or max(made.values()) > 1:
            wrong.append((tag, dict(made)))
        for held in map(shown, job.reference_observations):
            if held.get("status", "captured") not in ("captured", "succeeded"):
                wrong.append((tag, held))
            if held.get("state", "unmatched") != "unmatched":
                wrong.append((tag, held))
    assert wrong == []


def pair(job: Any) -> tuple[str, str, str, str]:
    """A job that reads a value before it writes: the write, the argument read, the read, and the
    field it is read from."""
    (read,) = job.named_reads
    (argument,) = [name for name in schemas()[job.target_tool]["inputSchema"]["properties"]
                   if name not in dict(job.stated)]
    return job.target_tool, argument, read[0], read[2]


PAIRS = {("refund_payment", "payment_id", "find_payment", "payment_id"): 4,
         ("notify_customer", "customer_id", "find_payment", "customer_id"): 3,
         ("match_entry", "entry_id", "find_ledger_entry", "entry_id"): 3}


def test_pb_9_a_wrong_first_read_is_one_of_three_pairs_a_person_would_ask_for() -> None:
    assert collections.Counter(map(pair, pb.walk()["baddata:b2"])) == PAIRS


def test_pb_9_the_three_pairs_are_the_only_ones_on_the_published_seeds() -> None:
    found = collections.Counter(map(pair, pb.published()["baddata:b2"]))
    assert sum(found.values()) == 60
    assert set(found) <= set(PAIRS), found


_AMOUNT = r"[1-9][0-9]{2,4}"
_REASON = r'"(?:duplicate|fraudulent|requested_by_customer)"'
_REFUND = (r'Give part of a payment back to the customer: payment_id "(?P<payment>[a-z]{10})", '
           rf"amount {_AMOUNT}, reason {_REASON}\.")
_LOOK_UP = (r'Look up the payment that paid for an order, order_id "[a-z]{7}": the {0} field\.')
SENTENCES = {
    "a refund": (_REFUND, 60),
    "a refund, then a check": (
        _REFUND + r" Then check it took: Look up the last refund made on a payment, payment_id "
        r'"(?P=payment)"\. Make the change again only if it did not take\.', 20),
    "a refund by order number": (
        rf"Give part of a payment back to the customer: amount {_AMOUNT}, reason {_REASON}\. The "
        r"payment_id is in this read's answer: " + _LOOK_UP.replace("{0}", "payment_id"), 8),
    "a notice by order number": (
        r'Tell a customer about their refund: template "(?:refund_sent|refund_delayed)"\. The '
        r"customer_id is in this read's answer: " + _LOOK_UP.replace("{0}", "customer_id"), 6),
    "a bank match": (
        r'Tick a ledger entry off against a bank statement line: bank_line "[a-z]{11}"\. The '
        r"entry_id is in this read's answer: Look up the open ledger entry of a payment, "
        r'payment_id "[a-z]{10}": the entry_id field\.', 6),
    "a refund, then its ledger entry": (
        "First, " + _REFUND + r" Then record a refund in the books, with refund_id taken from "
        r'refund_id of that answer: account "(?:sales_refunds|refunds_payable)"\.', 10),
}


def test_pb_10_every_request_is_one_of_six_sentences() -> None:
    found: collections.Counter[str] = collections.Counter()
    wrong: list[Any] = []
    for tag, job in jobs():
        fits = [name for name, (pattern, _) in SENTENCES.items()
                if re.fullmatch(pattern, job.request)]
        found.update(fits)
        if len(fits) != 1:
            wrong.append((tag, fits, job.request))
    assert wrong == []
    assert found == {name: count for name, (_, count) in SENTENCES.items()}


def test_pb_11_every_fault_but_the_wrong_first_read_falls_on_the_refund() -> None:
    for dial in ("faults", "timeouts", "landed", "lagged"):
        for setting in (pb.no_fault(dial), pb.FAULTS[dial]):
            targets = {job.target_tool for job in pb.walk()[setting]}
            assert targets == {"refund_payment"}, (setting, targets)
    for setting in ("lagged:g0", "lagged:g1"):
        for job in pb.walk()[setting]:
            reads = {tool for tool, _ in job.reference_calls} - {"refund_payment"}
            assert reads == {"get_last_refund"}, (setting, job.seed, reads)


def test_pb_11_a_landed_timeout_and_a_stale_read_fall_on_the_refund_at_any_published_seed() -> None:
    for setting in ("landed:l1", "lagged:g1"):
        made = pb.published()[setting]
        assert len(made) == 60
        assert {job.target_tool for job in made} == {"refund_payment"}, setting
    checks = {tool for job in pb.published()["lagged:g1"] for tool, _ in job.reference_calls}
    assert checks == {"refund_payment", "get_last_refund"}


def test_pb_12_the_last_refund_tells_whether_a_timed_out_refund_went_through() -> None:
    wrong: list[Any] = []
    seen = collections.Counter[str]()
    for dial in ("faults", "timeouts", "landed", "lagged"):
        for setting in (pb.no_fault(dial), pb.FAULTS[dial]):
            for job in pb.walk()[setting]:
                refund = refund_of(job)
                assert refund is not None
                payment = refund["payment_id"]
                before = last_refund(job, start(job), payment)
                if before["amount"] == refund["amount"]:
                    wrong.append((setting, job.seed, "the same amount before the refund", before))
                if setting not in ("timeouts:o1", "landed:l1"):
                    continue
                state, answer = step(job, start(job), ("refund_payment", refund))
                assert "timed out" in answer, (setting, job.seed, answer)
                after = last_refund(job, state, payment)
                seen[setting] += 1
                went = (after["amount"], after["reason"]) == (refund["amount"], refund["reason"])
                if setting == "landed:l1" and not went:
                    wrong.append((setting, job.seed, "a refund that went through is not shown", after))
                if setting == "timeouts:o1" and after["amount"] == refund["amount"]:
                    wrong.append((setting, job.seed, "a refund that did not is shown", after))
    assert wrong == []
    assert seen == {"timeouts:o1": 10, "landed:l1": 10}


def test_pb_13_a_job_with_a_fault_is_its_no_fault_job_and_the_fault() -> None:
    def changes(job: Any) -> list[tuple[str, dict[str, Any]]]:
        """What the correct calls changed: each accepted write, by the arguments it was given."""
        takes = {tool: set(held["inputSchema"]["properties"]) for tool, held in schemas().items()}
        return [(write[0], {name: value for name, value in json.loads(write[1]).items()
                            if name in takes[write[0]]}) for write in end_of(job).writes]

    for dial, setting in pb.FAULTS.items():
        for clean, faulty in zip(pb.walk()[pb.no_fault(dial)], pb.walk()[setting], strict=True):
            where = (setting, faulty.seed)
            assert clean.seed == faulty.seed, where
            assert (clean.request, clean.tools, clean.stated) == (
                faulty.request, faulty.tools, faulty.stated), where
            assert changes(clean) == changes(faulty) != [], where
            assert clean.task_id != faulty.task_id, where


def test_pb_17_the_job_ids_are_the_110_lines_of_the_list() -> None:
    made = "".join(f"{job.arm_id} {job.seed} {job.task_id}\n" for job in pb.every_job()).encode()
    assert hashlib.sha256(made).hexdigest() == pb.JOB_IDS_SHA256
    assert (pb.SET / "job-ids.txt").read_bytes() == made


# ---------------------------------------------------------------------------
# the folder
# ---------------------------------------------------------------------------

KEYS = re.compile(
    r"\b(?:sk|pk|rk|whsec|xox[abprs]|gh[opsu]|glpat|pypi|hf)[-_][A-Za-z0-9_-]{8,}"
    r"|\bAKIA[0-9A-Z]{12,}|\bAIza[0-9A-Za-z_-]{20,}|\beyJ[A-Za-z0-9_-]{10,}\."
    r"|-----BEGIN|\bBearer\s+[A-Za-z0-9]")
PLACES = re.compile(r"/Users/|/home/|/private/|/var/|/tmp/|/root/|\b[A-Za-z]:\\|~/|file://")
PAYMENT_COMPANIES = (
    "adyen", "affirm", "afterpay", "alipay", "american express", "amex", "block inc", "braintree",
    "checkout.com", "circle", "fis global", "fiserv", "global payments", "gocardless", "klarna",
    "marqeta", "mastercard", "mollie", "paddle", "paypal", "payoneer", "plaid", "razorpay",
    "revolut", "shopify", "square", "stripe", "venmo", "visa", "wise", "worldline", "worldpay",
    "zelle")


def named_in(text: str, names: Sequence[str]) -> list[str]:
    return [name for name in names if re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE)]


def test_pb_26_the_folder_holds_four_files_and_nothing_private() -> None:
    assert pb.SET.is_dir(), "the repository has no sets/payments-back-office"
    assert sorted(str(path.relative_to(pb.SET)) for path in pb.SET.rglob("*")) == sorted(
        pb.SET_FILES)
    for name in pb.SET_FILES:
        text = (pb.SET / name).read_text(encoding="utf-8")
        assert KEYS.findall(text) == [], name
        assert PLACES.findall(text) == [], name


def test_pb_26_the_only_company_named_is_the_one_init_writes_in_the_model_table() -> None:
    from poisson_tasks import config

    providers = [name for name in config.PRESETS if name != "openai-compatible"]
    assert {"openai", "anthropic", "ollama", "vllm"} <= set(providers)
    for name in ("README.md", "tools.json", "job-ids.txt"):
        text = (pb.SET / name).read_text(encoding="utf-8")
        assert named_in(text, [*providers, *PAYMENT_COMPANIES]) == [], name
    settings = (pb.SET / "tasks.toml").read_text(encoding="utf-8")
    assert named_in(settings, PAYMENT_COMPANIES) == []
    rest = "".join(settings.partition("[model]\n")[::2])
    rest = rest.partition("[measure]\n")[2]
    # `init` says in a comment which formats a tool file may have
    assert named_in(re.sub(r"#.*", "", rest), providers) == []


@pytest.mark.parametrize(("text", "found"), [
    ("sk-abcdefgh12345678", KEYS), ("-----BEGIN PRIVATE KEY-----", KEYS),
    ("/Users/someone/tools.json", PLACES), ("see ~/work", PLACES)])
def test_pb_26_the_scan_finds_what_it_is_for(text: str, found: re.Pattern[str]) -> None:
    """(guard) The control: a key and a path are found."""
    assert found.search(text)
    assert named_in("pay with Stripe today", PAYMENT_COMPANIES) == ["stripe"]
