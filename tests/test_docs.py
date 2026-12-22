"""The Python code in the README and the docs has to fit the package."""
import ast
import inspect
import re
import textwrap
from pathlib import Path

from phone_verify import services
from phone_verify.backends.console import ConsoleBackend

ROOT = Path(__file__).parent.parent
# A block goes on for as long as its lines are indented deeper than the directive.
PYTHON_BLOCK = re.compile(r"^( *)\.\. code-block:: python\n((?:\1 +.*\n| *\n)+)", re.MULTILINE)


def blocks_that_use(names):
    """The Python blocks that use the package, each as its page and its syntax tree."""
    uses_package = re.compile(r"from phone_verify|\b(?:" + "|".join(names) + r")\(")
    for page in [ROOT / "README.rst", *(ROOT / "docs").glob("*.rst")]:
        text = page.read_text(encoding="utf-8")
        for block in PYTHON_BLOCK.finditer(text):
            source = textwrap.dedent(block[2])
            if not uses_package.search(source):
                continue  # Often a piece of the settings, which is not valid Python on its own.
            if ">>>" in source:
                # A console session. Keep what is typed and blank out the answers.
                source = "\n".join(line[4:] if line.startswith((">>> ", "... ")) else "" for line in source.split("\n"))
            # The empty lines in front turn the line numbers into those of the page.
            yield page.name, ast.parse("\n" * text.count("\n", 0, block.start(2)) + source, filename=page.name)


def test_docs_use_names_and_arguments_that_exist():
    backend = ConsoleBackend()
    # The docs use these two names for our objects. The signature of a bound method has no self.
    objects = {"backend": backend, "service": services.PhoneVerificationService("", backend)}
    ours = {
        name: member
        for owner in (services, *objects.values())
        for name, member in inspect.getmembers(owner, callable)
        if not name.startswith("_")
    }
    blocks = list(blocks_that_use(ours))
    assert blocks, "No code in the docs uses the package."

    wrong = []
    for page, tree in blocks:
        for node in ast.walk(tree):
            try:
                if isinstance(node, ast.ImportFrom) and str(node.module).startswith("phone_verify"):
                    exec(ast.unparse(node), {})
                elif isinstance(node, ast.Call):
                    owner, _, name = ast.unparse(node.func).rpartition(".")
                    function = getattr(objects[owner], name) if owner in objects else ours.get(name)
                    if function:
                        # shortcut: reports a call with * or ** as wrong, skip those once the docs have one
                        inspect.signature(function).bind(*node.args, **{k.arg: k for k in node.keywords})
            except (AttributeError, ImportError, TypeError) as error:
                wrong.append(f"{page}:{node.lineno}: {ast.unparse(node)}: {error}")
    assert not wrong, "\n".join(wrong)
