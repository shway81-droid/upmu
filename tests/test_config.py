from upmu import config as c


def test_ledger_selectors_from_spec():
    assert c.FRAME_URL_KEY == "retrieveDocRegistRegstrList"
    assert c.LEDGER["drafter"] == "#reportr"
    assert c.LEDGER["date_from_basic"] == "#basicReportDe"
    assert c.LEDGER["date_to_basic"] == "#basicReportDe3"
    assert c.LEDGER["date_from_detail"] == "#reportDe"
    assert c.LEDGER["date_to_detail"] == "#reportDe3"
    assert c.LEDGER["page_unit"] == "#pageUnit"
    assert c.LEDGER["doc_kind"] == "#docKnd"
    assert c.LEDGER["check_all"] == "#chkAll"
    assert c.LEDGER["row_check"] == 'input[name="docinfo"]'
    assert c.LEDGER["pc_save"] == 'a[onclick*="doCallFileManagerExtra"]'
    assert c.LEDGER["non_electronic"] == 'img[alt^="비전자문서"]'
    assert c.PAGE_SIZE == 50


def test_save_window_ids_from_spec():
    assert c.SAVE_WIN["process"] == "WXSClient.exe"
    assert c.SAVE_WIN["ie_class"] == "Internet Explorer_Server"
    assert (c.SAVE_WIN["body"], c.SAVE_WIN["attach"]) == ("hwpsave", "attsave")
    assert c.SAVE_WIN["pdf"] == "HWPDISTSAVE02"
    assert c.SAVE_WIN["name_format"] == "CHOSAVE03"
    assert c.SAVE_WIN["confirm_class"] == "Lbtn"
    assert c.SAVE_WIN["message"] == "pMsg"
    assert c.SAVE_WIN["folder_ok_id"] == 1
    assert c.SAVE_TEXT["all_saved"] == "결재문서들을 모두 저장하였습니다"
    assert c.SAVE_TEXT["cancelled"] == "저장을 취소하였습니다"


def test_folder_names():
    assert (c.INBOX_DIR, c.WORK_DIR, c.ROSTER_FILE) == ("_받는중", "_작업", "담당자.csv")
    assert c.PROFILE_DIR.parts[-2:] == ("upmu-pahak", "chrome-profile")
