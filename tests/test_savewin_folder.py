from upmu.savewin import set_save_folder


def test_set_save_folder_creates_file(tmp_path):
    ini = tmp_path / "HandyX" / "hxdata.ini"
    assert set_save_folder(tmp_path / "업무파악" / "_받는중", ini)
    text = ini.read_bytes().decode("cp949")
    assert text == f"[File]\r\nRecent={tmp_path}\\업무파악\\_받는중\\\r\n"


def test_set_save_folder_replaces_recent_and_keeps_other_lines(tmp_path):
    ini = tmp_path / "hxdata.ini"
    ini.write_bytes("[Other]\r\nA=1\r\n[File]\r\nRecent=C:\\예전\\_받는중\\\r\nB=2\r\n".encode("cp949"))
    assert set_save_folder(tmp_path / "새" / "_받는중", ini)
    text = ini.read_bytes().decode("cp949")
    assert text == f"[Other]\r\nA=1\r\n[File]\r\nRecent={tmp_path}\\새\\_받는중\\\r\nB=2\r\n"


def test_set_save_folder_adds_key_to_existing_section(tmp_path):
    ini = tmp_path / "hxdata.ini"
    ini.write_bytes(b"[File]\r\nB=2\r\n")
    assert set_save_folder(tmp_path / "x", ini)
    assert ini.read_bytes().decode("cp949") == f"[File]\r\nRecent={tmp_path}\\x\\\r\nB=2\r\n"


def test_read_save_folder(tmp_path):
    from upmu.savewin import read_save_folder
    ini = tmp_path / "hxdata.ini"
    assert read_save_folder(ini) is None
    ini.write_bytes("[File]\r\nRecent=C:\\예전\\_받는중\\\r\n".encode("cp949"))
    assert read_save_folder(ini) == "C:\\예전\\_받는중\\"


def test_set_save_folder_refuses_path_outside_cp949(tmp_path):
    ini = tmp_path / "hxdata.ini"
    assert not set_save_folder(tmp_path / "😀", ini)
    assert not ini.exists()
