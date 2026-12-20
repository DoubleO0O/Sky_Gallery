"""Read individual test identities from verbose Arch build logs."""
import re

from record_modules import require


def python_tests(trace):
    """Read unique verbose unittest successes, including the archived helper trace."""
    summaries = list(re.finditer(r"^Ran ([1-9][0-9]*) tests in [0-9]+(?:\.[0-9]+)?s\n\nOK$", trace, re.M))
    require(len(summaries) == 1 and len(re.findall(r"^Ran ", trace, re.M)) == 1, "incomplete suite")
    summary, = summaries
    # The first mixed-cache test emitted the helper's commit marker on stdout
    # between unittest's prefix and status. Only that exact pair is admissible.
    name = "test_mixed_batch_checks_cached_and_streamed_packages_before_install"
    header = f"{name} (test_pacman_cache.SystemCache.{name}) ... "
    lines = trace[:summary.start()].splitlines()
    seen = set()
    for i, line in enumerate(lines):
        if line == "ok":
            require(i > 0 and lines[i-1] == header+"SG-COMMIT", "unmatched test status")
        if not line.startswith("test_"):
            continue
        if line == header+"SG-COMMIT":
            require(i+1 < len(lines) and lines[i+1] == "ok", "incomplete helper test")
            line = header+"ok"
        result = re.fullmatch(r"(test_\w+) \(([\w.]+)\.\1\) \.\.\. ok", line)
        require(result and line not in seen, "duplicate or incomplete test")
        seen.add(line)
    require(len(seen) == int(summary[1]) and not re.search(r"^(?:test_|ok$)", trace[summary.end():], re.M),
            "incomplete suite")
    return frozenset(seen)


def rust_tests(trace):
    """Cargo can finish in any order. Require every named case to finish once."""
    lines = trace.splitlines()
    starts = [i for i, row in enumerate(lines) if row.startswith("running ")]
    ends = [i for i, row in enumerate(lines) if row.startswith("test result:")]
    require(len(starts) == len(ends) == 1 and starts[0] < ends[0], "incomplete Rust run")
    start, end = starts[0], ends[0]
    count = re.fullmatch(r"running ([1-9][0-9]*) tests?", lines[start])
    result = re.fullmatch(r"test result: ok\. ([1-9][0-9]*) passed; 0 failed; 0 ignored; "
                          r"0 measured; 0 filtered out; finished in [0-9]+(?:\.[0-9]+)?s", lines[end])
    require(count and result and count[1] == result[1], "inconsistent Rust totals")
    names = set()
    for i, line in enumerate(lines):
        if i != end and line.startswith("test "):
            case = re.fullmatch(r"test (\w+(?:::\w+)*) \.\.\. ok", line)
            require(start < i < end and case and case[1] not in names, "duplicate or incomplete Rust test")
            names.add(case[1])
    require(len(names) == int(count[1]), "missing Rust tests")
    return frozenset(names)
