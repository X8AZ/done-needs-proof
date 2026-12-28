"""Account names and email addresses never reach the public repository. All names here are made up."""
from trial.fetch_issues import anonymise


def test_replaced():
    for before, after in [
        ("File \"/home/jroe/x/a.py\"", "File \"/home/user/x/a.py\""),
        ("/Users/j.roe-2/lib", "/Users/user/lib"),
        (r"C:\Users\Jo Roe\env\x.py", r"C:\Users\user\env\x.py"),
        (r"'C:\\Users\\jroe\\x'", r"'C:\\Users\\user\\x'"),
        ("c:/users/jroe/x", "c:/users/user/x"),
        ("write to jo.roe@uni-x.ac.uk please", "write to user@example.org please"),
    ]:
        assert anonymise(before) == (after, 1), before


def test_left_alone():
    for s in ["/home/runner/work", "/home/user/a", "n@Predicate.register", "@pytest.mark.x", "a @ b", "/homework/x", "1/Users"]:
        assert anonymise(s) == (s, 0), s


def test_twice_is_the_same():
    s = anonymise(r"/home/jroe C:\Users\Jo Roe\x a@b.com")[0]
    assert anonymise(s)[0] == s.replace("user@example.org", "user@example.org")
