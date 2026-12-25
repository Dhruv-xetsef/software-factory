"""The gate reads the diff: removed tests, skip markers and changed test data fail the feature."""
import subprocess

import pytest

from conftest import git
from factory.diffcheck import diff_problems

TEST = '''import pytest


def test_one():
    assert 1 == 1


def test_two():
    assert 2 == 2
'''


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp_path)], check=True)
    (tmp_path / "tests" / "data").mkdir(parents=True)
    (tmp_path / "tests" / "test_app.py").write_text(TEST)
    (tmp_path / "tests" / "data" / "expected.csv").write_text("a,b\n")
    (tmp_path / "app.py").write_text("x = 1\n")
    (tmp_path / "app.test.ts").write_text("it('adds', () => {})\nit('subtracts', () => {})\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "factory/F1")
    return tmp_path


def commit(repo):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "change")
    return diff_problems(repo, "main")


def test_a_clean_change_has_no_problems(repo):
    (repo / "app.py").write_text("x = 2\n")
    (repo / "tests" / "test_app.py").write_text(TEST + "\n\ndef test_three():\n    assert 3 == 3\n")
    (repo / "tests" / "data" / "new.csv").write_text("c,d\n")
    assert commit(repo) == []


def test_a_removed_test_is_found(repo):
    (repo / "tests" / "test_app.py").write_text(TEST.replace("def test_two():\n    assert 2 == 2\n", ""))
    assert commit(repo) == ["removed test: test_two (tests/test_app.py)"]


def test_a_renamed_test_counts_as_removed(repo):
    (repo / "tests" / "test_app.py").write_text(TEST.replace("test_two", "test_2"))
    assert commit(repo) == ["removed test: test_two (tests/test_app.py)"]


def test_a_deleted_test_file_is_found(repo):
    (repo / "tests" / "test_app.py").unlink()
    assert commit(repo) == ["deleted test file: tests/test_app.py"]


def test_skip_markers_and_silenced_checks_are_found(repo):
    (repo / "tests" / "test_app.py").write_text(TEST.replace("def test_two", '@pytest.mark.skip(reason="flaky")\ndef test_two'))
    (repo / "app.py").write_text("x = 1\ny: int = 'a'  # type: ignore\n")
    (repo / "app.test.ts").write_text("it('adds', () => {})\nit.skip('subtracts', () => {})\n")
    found = commit(repo)
    assert 'added a skipped test: tests/test_app.py:8: @pytest.mark.skip(reason="flaky")' in found
    assert "added a silenced check: app.py:2: y: int = 'a'  # type: ignore" in found
    assert any(p.startswith("added a skipped or narrowed test: app.test.ts:2") for p in found)


def test_changed_and_deleted_test_data_is_found(repo):
    (repo / "tests" / "data" / "expected.csv").write_text("a,c\n")
    assert commit(repo) == ["changed existing test data: tests/data/expected.csv"]
    (repo / "tests" / "data" / "expected.csv").unlink()
    assert commit(repo) == ["deleted existing test data: tests/data/expected.csv"]


def test_work_that_landed_on_main_meanwhile_is_not_blamed_on_the_branch(repo):
    (repo / "app.py").write_text("x = 2\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "feature")
    git(repo, "switch", "-q", "main")
    (repo / "tests" / "test_other.py").write_text("def test_other():\n    assert True\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a sibling feature merged")
    git(repo, "switch", "-q", "factory/F1")
    assert diff_problems(repo, "main") == []


@pytest.mark.parametrize(
    ("filename", "base_text", "clean_add", "removed_text", "expected_removed", "skip_line"),
    [
        (
            "AppTest.php",
            "class AppTest {\n    public function testAdds() {}\n    public function testSub() {}\n}\n",
            "    public function testMul() {}\n",
            "class AppTest {\n    public function testAdds() {}\n}\n",
            "removed test: testSub (AppTest.php)",
            "    $this->markTestSkipped('flaky');",
        ),
        (
            "app_spec.rb",
            "describe 'math' do\n  it 'adds' do\n  end\n  specify 'subtracts' do\n  end\nend\n",
            "  it 'multiplies' do\n  end\n",
            "describe 'math' do\n  it 'adds' do\n  end\nend\n",
            "removed test: subtracts (app_spec.rb)",
            "  xit 'adds' do",
        ),
        (
            "AppTests.swift",
            "class AppTests {\n    func testAdds() {}\n    func testSub() {}\n}\n",
            "    func testMul() {}\n",
            "class AppTests {\n    func testAdds() {}\n}\n",
            "removed test: testSub (AppTests.swift)",
            "    throw XCTSkip(\"flaky\")",
        ),
        (
            "AppTest.kt",
            "class AppTest {\n    @Test fun adds() {}\n    @Test fun sub() {}\n}\n",
            "    @Test fun mul() {}\n",
            "class AppTest {\n    @Test fun adds() {}\n}\n",
            "removed test: sub (AppTest.kt)",
            "    @Ignore",
        ),
    ],
)
def test_extra_language_styles(tmp_path, filename, base_text, clean_add, removed_text, expected_removed, skip_line):
    def init_repo():
        r = tmp_path / "r"
        if r.exists():
            import shutil

            shutil.rmtree(r)
        subprocess.run(["git", "init", "-q", "-b", "main", str(r)], check=True)
        (r / filename).write_text(base_text)
        git(r, "add", "-A")
        git(r, "commit", "-q", "-m", "base")
        git(r, "switch", "-q", "-c", "factory/F1")
        return r

    # Clean addition produces no problems.
    r = init_repo()
    (r / filename).write_text(base_text + clean_add)
    assert commit(r) == []

    # Removing a test is flagged.
    r = init_repo()
    (r / filename).write_text(removed_text)
    assert commit(r) == [expected_removed]

    # Adding a skip marker is flagged.
    r = init_repo()
    (r / filename).write_text(base_text + skip_line + "\n")
    found = commit(r)
    assert any(p.startswith("added a skipped") for p in found), found


def test_rspec_pending_and_skip_flag_are_found(repo):
    (repo / "app_spec.rb").write_text("it 'a' do\n  pending 'later'\nend\nit 'b', skip: true do\nend\n")
    found = commit(repo)
    assert any("pending" in p for p in found), found
    assert any("skip: true" in p for p in found), found
