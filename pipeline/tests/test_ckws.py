"""Signing and field translation for the CloudKit REST backend."""
import base64
import hashlib
import json
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from iwpipe import ckws


@pytest.fixture(scope="module")
def key(tmp_path_factory):
    path = tmp_path_factory.mktemp("secrets") / "k.pem"
    private = ec.generate_private_key(ec.SECP256R1())
    path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    return path


def test_key_loads_and_signature_verifies(key):
    private = ckws.load_key(key)
    date, body = "2026-01-25T22:15:43Z", b'{"a":1}'
    path = "/database/1/iCloud.x/development/public/records/modify"
    signature = ckws.sign(private, date, body, path)

    message = f"{date}:{ckws.body_hash(body)}:{path}".encode()
    private.public_key().verify(
        base64.b64decode(signature), message, ec.ECDSA(hashes.SHA256())
    )


def test_body_hash_is_base64_sha256():
    assert ckws.body_hash(b"hello") == base64.b64encode(
        hashlib.sha256(b"hello").digest()
    ).decode()


def test_date_has_no_fraction_and_ends_in_z():
    stamp = ckws.iso_now()
    assert stamp.endswith("Z") and "." not in stamp
    datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")


def test_subpath_shape():
    assert ckws.subpath("iCloud.x", "production", "records/modify") == (
        "/database/1/iCloud.x/production/public/records/modify"
    )


CKTOOL_FIELDS = {
    "name": {"type": "stringType", "value": "Interstate Classic"},
    "date": {"type": "timestampType", "value": "2026-10-17T16:00:00Z"},
    "location": {"type": "locationType", "value": {"latitude": 41.2, "longitude": -79.4}},
    "userID": {"type": "referenceType", "value": {"recordName": "_abc", "action": "NONE"}},
    "ageGroups": {"type": "stringListType", "value": ["Youth", "Jr High"]},
    "logo": {"type": "assetType", "value": "LOGO"},
}


def test_field_translation():
    receipt = {"fileChecksum": "c", "size": 10, "receipt": "r"}
    out = ckws.to_ckws_fields(CKTOOL_FIELDS, {"LOGO": receipt})
    assert out["name"] == {"value": "Interstate Classic"}
    assert out["ageGroups"] == {"value": ["Youth", "Jr High"]}
    assert out["location"]["value"]["latitude"] == 41.2
    assert out["userID"]["value"]["recordName"] == "_abc"
    assert out["logo"] == {"value": receipt}
    # 2026-10-17T16:00:00Z in milliseconds
    expected = int(datetime(2026, 10, 17, 16, tzinfo=timezone.utc).timestamp() * 1000)
    assert out["date"] == {"value": expected}


def test_an_unuploaded_asset_is_an_error():
    with pytest.raises(ckws.CKWSError):
        ckws.to_ckws_fields(CKTOOL_FIELDS, {})


def test_post_sends_the_three_signed_headers(key, monkeypatch):
    sent = {}

    class Response:
        status_code = 200
        text = "{}"
        def json(self):
            return {"ok": True}

    class Session:
        def post(self, url, data=None, headers=None, timeout=None):
            sent.update(url=url, data=data, headers=headers)
            return Response()

    client = ckws.Client(key, "KEYID", "iCloud.x", "development", session=Session())
    client.post("records/modify", {"operations": []})
    assert sent["url"].startswith("https://api.apple-cloudkit.com/database/1/iCloud.x/development/public/")
    assert sent["headers"]["X-Apple-CloudKit-Request-KeyID"] == "KEYID"
    assert sent["headers"]["X-Apple-CloudKit-Request-SignatureV1"]
    assert json.loads(sent["data"]) == {"operations": []}


def test_delete_quotes_the_change_tag_and_tolerates_a_missing_record(key):
    calls = []

    class Response:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload
            self.text = json.dumps(payload)
        def json(self):
            return self._payload

    class Session:
        def __init__(self, lookup):
            self.lookup = lookup
        def post(self, url, data=None, headers=None, timeout=None):
            body = json.loads(data)
            calls.append((url.rsplit("/", 1)[-1], body))
            if url.endswith("lookup"):
                return Response({"records": [self.lookup]})
            return Response({"records": [{"recordName": "R1"}]})

    client = ckws.Client(key, "K", "iCloud.x", "development",
                         session=Session({"recordName": "R1", "recordChangeTag": "tag7"}))
    client.delete_record("R1")
    assert calls[0][0] == "lookup"
    assert calls[1][1]["operations"][0]["record"]["recordChangeTag"] == "tag7"

    calls.clear()
    gone = ckws.Client(key, "K", "iCloud.x", "development",
                       session=Session({"serverErrorCode": "NOT_FOUND"}))
    gone.delete_record("R9")
    assert [c[0] for c in calls] == ["lookup"]


def test_keys_are_chosen_per_environment(monkeypatch):
    """A development key gets a 401 in production, so each has its own id."""
    from iwpipe import cktool, config

    monkeypatch.setattr(config, "CLOUDKIT_KEY_ID", "DEV")
    monkeypatch.setattr(config, "CLOUDKIT_KEY_ID_PRODUCTION", "PROD")
    assert config.cloudkit_key_id("development") == "DEV"
    assert config.cloudkit_key_id("production") == "PROD"

    monkeypatch.setattr(config, "CLOUDKIT_KEY_ID_PRODUCTION", "")
    assert cktool.rest_client("production") is None
    with pytest.raises(cktool.NoWriteAccess):
        cktool.require_client("production")


def _create_client(commits, lookup_fails=False):
    class Client:
        def __init__(self):
            self.asked = []

        def upload_asset(self, rt, field, path):
            return {"receipt": field}

        def create_record(self, rt, fields, record_name=None):
            self.asked.append(record_name)
            raise ckws.CKWSError("records/modify failed (504): gateway timeout")

        def change_tag(self, name):
            if lookup_fails:
                raise ckws.CKWSError("records/lookup failed (503)")
            return "tag" if commits and name == self.asked[-1] else None

    return Client()


CREATE_FIELDS = {
    "name": {"type": "stringType", "value": "Interstate Classic"},
    "date": {"type": "timestampType", "value": "2026-10-17T16:00:00Z"},
    "logo": {"type": "assetType", "value": "LOGO"},
    "flyer": {"type": "assetType", "value": "FLYER"},
}


def test_a_create_that_errors_after_commit_is_adopted_not_duplicated(tmp_path):
    from iwpipe import cktool

    client = _create_client(commits=True)
    name = cktool.create_record(client, CREATE_FIELDS, tmp_path / "a", tmp_path / "b")
    assert client.asked == [name]


@pytest.mark.parametrize("lookup_fails", [False, True])
def test_a_create_that_did_not_commit_is_an_error(tmp_path, lookup_fails):
    from iwpipe import cktool

    with pytest.raises(ckws.CKWSError):
        cktool.create_record(_create_client(False, lookup_fails), CREATE_FIELDS, tmp_path / "a", tmp_path / "b")


def test_each_create_names_its_own_record(key):
    sent = []

    class Session:
        def post(self, url, data=None, headers=None, timeout=None):
            record = json.loads(data)["operations"][0]["record"]
            sent.append(record["recordName"])

            class Answer:
                status_code = 200
                @staticmethod
                def json():
                    return {"records": [{"recordName": record["recordName"]}]}
            return Answer

    client = ckws.Client(key, "K", "iCloud.x", "development", session=Session())
    assert client.create_record("Event", {}, record_name="MINE") == "MINE"
    assert sent == ["MINE"]


@pytest.mark.parametrize("answer", [
    {"records": [{"serverErrorCode": "THROTTLED"}]}, {"records": []}, {},
])
def test_only_not_found_means_a_record_is_gone(key, monkeypatch, answer):
    """Any other answer would make a delete that never happened look done."""
    client = ckws.Client(key, "K", "iCloud.x", "development", session=object())
    monkeypatch.setattr(client, "post", lambda operation, payload: answer)
    with pytest.raises(ckws.CKWSError):
        client.delete_record("R9")
    monkeypatch.setattr(client, "post", lambda *a: {"records": [{"serverErrorCode": "NOT_FOUND"}]})
    assert client.change_tag("R9") is None


def test_a_delete_cloudkit_does_not_confirm_is_an_error(key, monkeypatch):
    client = ckws.Client(key, "K", "iCloud.x", "development", session=object())
    answers = {"records/lookup": {"records": [{"recordChangeTag": "t"}]}, "records/modify": {}}
    monkeypatch.setattr(client, "post", lambda operation, payload: answers[operation])
    with pytest.raises(ckws.CKWSError):
        client.delete_record("R9")


def test_an_unresolved_create_names_its_record(tmp_path, capsys):
    from iwpipe import cktool

    client = _create_client(False, lookup_fails=True)
    with pytest.raises(ckws.CKWSError):
        cktool.create_record(client, CREATE_FIELDS, tmp_path / "a", tmp_path / "b")
    assert client.asked[0] in capsys.readouterr().out
