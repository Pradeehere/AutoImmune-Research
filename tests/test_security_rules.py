"""The security rules of the platform find a problem however the call is written, and leave ordinary code alone.

One real Semgrep scan per language (Docker), so every example is judged by the tool that gate V3 uses."""
import textwrap

import pytest

from pipeline import sandbox

JAVA = {
    "runtime-exec": [
        'Runtime.getRuntime().exec("ls " + id);',
        'java.lang.Runtime.getRuntime().exec("ls " + id);',                       # what semgrep.yml misses
        'Runtime runtime = Runtime.getRuntime(); runtime.exec("ls");',
        'new ProcessBuilder("ls", id).start();',
        'new java.lang.ProcessBuilder("ls", id).start();'],
    "sql-string-concatenation": [
        'String q = "SELECT * FROM orders WHERE id = " + id;',
        'String q = "select * from orders where id = ".concat(id);',
        'String q = String.format("DELETE FROM orders WHERE id = %s", id);',
        'String q = "UPDATE orders SET x = %s".formatted(id);',
        'var q = new StringBuilder("SELECT * FROM orders WHERE id = ").append(id);'],
    "unsafe-deserialization": ["new ObjectInputStream(in).readObject();", "new java.io.ObjectInputStream(in).readObject();"],
    "dynamic-code": ["Class.forName(id);", "new javax.script.ScriptEngineManager();"],
    "hardcoded-secret": ['String apiKey = "abc123";', 'this.password = "abc123";'],
    "weak-hash": ['MessageDigest.getInstance("MD5");', 'java.security.MessageDigest.getInstance("sha1");'],
    "print-stack-trace": ["error.printStackTrace();"],
}
JAVA_FINE = [
    'String q = "SELECT * FROM orders WHERE id = ?";', 'String q = "SELECT * " + "FROM orders";',
    'String text = "Order " + id;', 'String text = String.format("Order %s", id);',
    'MessageDigest.getInstance("SHA-256");', 'Class.forName("org.example.Driver");', "executor.exec(id);",
    "String token = request.token();"]
PYTHON = {
    "python-dynamic-evaluation": ["eval(value)", "exec(value)"],
    "python-shell-command": ["os.system(value)", "system(value)", "sp.run(value, shell=True)", "os.popen(value)"],
    "python-subprocess": ["sp.run(['ls', value])", "sp.Popen(['ls'])"],
    "python-sql-from-text": ["db.execute('SELECT * FROM t WHERE id=' + value)", "db.execute(f'SELECT * FROM t WHERE id={value}')",
                             "db.execute('SELECT * FROM t WHERE id=%s' % value)", "db.execute('SELECT {}'.format(value))"],
    "python-unsafe-pickle-load": ["pickle.loads(value)"],
    "python-unsafe-yaml-load": ["yaml.load(value)", "yaml.load(value, Loader=yaml.Loader)"],
    "python-tls-check-off": ["requests.get(value, verify=False)"],
}
PYTHON_FINE = ["db.execute('SELECT * FROM t WHERE id=%s', (value,))", "yaml.safe_load(value)", "yaml.load(value, Loader=yaml.SafeLoader)",
               "json.loads(value)", "requests.get(value, timeout=5)", "literal_eval(value)"]


def java_file(statements):
    methods = "\n".join(f"    void m{n}(String id, java.io.InputStream in, Exception error) throws Exception {{\n        {s}\n    }}"
                        for n, s in enumerate(statements))
    return ("import java.io.*;\nimport java.security.MessageDigest;\n\nclass Example {\n    String password;\n" + methods + "\n}\n")


def python_file(statements):
    head = "import json, os, pickle, ssl\nimport subprocess as sp\nfrom ast import literal_eval\nfrom os import system\n\nimport requests, yaml\n\n\n"
    return head + "\n\n".join(f"def m{n}(value, db):\n{textwrap.indent(s, '    ')}" for n, s in enumerate(statements)) + "\n"


@pytest.mark.docker
@pytest.mark.parametrize("name, make, bad, fine, options", [
    ("Example.java", java_file, JAVA, JAVA_FINE, {"rules_file": "semgrep-v2.yml"}),
    ("example.py", python_file, PYTHON, PYTHON_FINE, {"rules_file": "semgrep-python.yml", "extension": ".py"}),
], ids=["java", "python"])
def test_every_spelling_is_found_and_ordinary_code_is_not(tmp_path, name, make, bad, fine, options):
    from test_sandbox import docker_skip_reason
    if reason := docker_skip_reason():
        pytest.skip(reason)
    expected = [(rule, statement) for rule, statements in bad.items() for statement in statements] + [(None, s) for s in fine]
    source = tmp_path / "src" / name
    source.parent.mkdir()
    source.write_text(make([statement for _, statement in expected]), encoding="utf-8")
    _, findings, problem, _ = sandbox._semgrep(tmp_path, sandbox.REPO, 180, scan_roots=("src",), file_prefix="", **options)
    assert problem is None
    lines = source.read_text(encoding="utf-8").splitlines()
    found = {}
    for finding in findings:
        found.setdefault(lines[finding["line"] - 1].strip(), set()).add(finding["rule_id"])
    wrong = {statement: (rule, sorted(found.get(statement, ()))) for rule, statement in expected
             if found.get(statement, set()) != ({rule} if rule else set())}
    assert wrong == {}
