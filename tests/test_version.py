from upmu import __version__, config


def test_version_is_semver():
    assert __version__ == "0.1.2"


def test_title_marks_trial_below_1():
    assert config.app_title("0.1.0") == "업무파악 0.1.0 시험판"
    assert config.app_title("0.9.12") == "업무파악 0.9.12 시험판"


def test_title_plain_from_1():
    assert config.app_title("1.0.0") == "업무파악 1.0.0"
