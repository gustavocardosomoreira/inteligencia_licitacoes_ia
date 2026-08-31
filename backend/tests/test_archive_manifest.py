"""Adversarial tests for safe, bounded archive-member inspection."""

import os
import stat
import struct
import zipfile

import pytest

from app.services.archive_manifest import (
    ArchiveInspectionPolicy,
    ArchiveManifestInspector,
    ArchiveMemberRejected,
)


def _zip(path, entries):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content, kwargs in entries:
            info = zipfile.ZipInfo(name)
            for key, value in kwargs.items():
                setattr(info, key, value)
            archive.writestr(info, content)


def test_manifest_rejects_traversal_symlink_device_and_encrypted_members(tmp_path):
    archive_path = tmp_path / "hostile.zip"
    symlink = zipfile.ZipInfo("link.txt")
    symlink.create_system = 3
    symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
    device = zipfile.ZipInfo("device")
    device.create_system = 3
    device.external_attr = (stat.S_IFCHR | 0o600) << 16
    encrypted = zipfile.ZipInfo("secret.txt")
    encrypted.flag_bits |= 0x1
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../../outside.txt", b"outside")
        archive.writestr(symlink, b"target")
        archive.writestr(device, b"device")
        archive.writestr(encrypted, b"secret")
        archive.writestr("safe.txt", b"safe")
    # zipfile does not create encrypted members. Mark the local and central
    # headers as encrypted so the manifest guard is exercised without adding
    # a third-party fixture generator.
    raw = bytearray(archive_path.read_bytes())
    local_offset = raw.find(b"PK\x03\x04")
    secret_offset = raw.find(b"secret.txt")
    central_offset = raw.find(b"PK\x01\x02")
    assert local_offset >= 0 and secret_offset >= 0 and central_offset >= 0
    # The fixture is sorted by the inspector, but locate the header that owns
    # secret.txt by walking the two header name lengths.
    cursor = 0
    while True:
        cursor = raw.find(b"PK\x03\x04", cursor)
        if cursor < 0:
            break
        name_length = struct.unpack_from("<H", raw, cursor + 26)[0]
        name = bytes(raw[cursor + 30 : cursor + 30 + name_length])
        if name == b"secret.txt":
            struct.pack_into("<H", raw, cursor + 6, 1)
            break
        cursor += 4
    cursor = 0
    while True:
        cursor = raw.find(b"PK\x01\x02", cursor)
        if cursor < 0:
            break
        name_length = struct.unpack_from("<H", raw, cursor + 28)[0]
        name = bytes(raw[cursor + 46 : cursor + 46 + name_length])
        if name == b"secret.txt":
            struct.pack_into("<H", raw, cursor + 8, 1)
            break
        cursor += 4
    archive_path.write_bytes(raw)

    manifest = ArchiveManifestInspector().inspect(archive_path)
    statuses = {member.path: member.status for member in manifest.members}

    assert statuses["../../outside.txt"] == "rejected_traversal"
    assert statuses["link.txt"] == "rejected_symlink"
    assert statuses["device"] == "rejected_device"
    assert statuses["secret.txt"] == "rejected_encrypted"
    assert statuses["safe.txt"] == "ok"
    assert manifest.member("safe.txt").sha256


def test_manifest_counts_pages_for_pdf_members(tmp_path):
    archive_path = tmp_path / "pdf-pages.zip"
    pdf = (
        b"%PDF-1.7\n"
        b"1 0 obj << /Type /Page >> endobj\n"
        b"2 0 obj << /Type /Pages /Count 2 >> endobj\n"
        b"3 0 obj << /Type /Page >> endobj\n"
    )
    _zip(archive_path, [("documents/edital.pdf", pdf, {})])

    member = ArchiveManifestInspector().inspect(archive_path).member(
        "documents/edital.pdf"
    )

    assert member.page_count == 2
    assert member.to_dict()["page_count"] == 2


def test_manifest_enforces_member_bytes_depth_and_nested_archive_limits(tmp_path):
    nested_path = tmp_path / "nested.zip"
    with zipfile.ZipFile(nested_path, "w") as nested:
        nested.writestr("nested.txt", b"nested")
    outer_path = tmp_path / "outer.zip"
    with zipfile.ZipFile(outer_path, "w") as outer:
        outer.writestr("nested.zip", nested_path.read_bytes())
        outer.writestr("too-large.txt", b"0123456789")
        outer.writestr("third.txt", b"third")

    policy = ArchiveInspectionPolicy(max_members=3, max_expanded_bytes=20, max_member_bytes=8, max_depth=0)
    manifest = ArchiveManifestInspector(policy).inspect(outer_path)
    statuses = {member.path: member.status for member in manifest.members}

    assert statuses["nested.zip"] == "nested_archive_limit"
    assert statuses["too-large.txt"] == "rejected_member_bytes"
    assert len(manifest.members) == 3
    assert any("member" in warning for warning in manifest.warnings)

    member_limited = ArchiveManifestInspector(
        ArchiveInspectionPolicy(max_members=2, max_member_bytes=1024, max_depth=0)
    ).inspect(outer_path)
    assert len(member_limited.members) == 2
    assert member_limited.truncated is True


def test_manifest_inspection_does_not_extract_outside_temp_containment(tmp_path):
    archive_path = tmp_path / "safe.zip"
    _zip(archive_path, [("docs/file.txt", b"hello", {})])
    destination = tmp_path / "destination"
    destination.mkdir()

    extracted = ArchiveManifestInspector().extract_member(archive_path, "docs/file.txt", destination)

    assert extracted == destination / "docs" / "file.txt"
    assert extracted.read_bytes() == b"hello"
    assert not (tmp_path / "file.txt").exists()
    with pytest.raises(ArchiveMemberRejected):
        ArchiveManifestInspector().extract_member(archive_path, "../../outside.txt", destination)


def test_manifest_rejects_symlinked_archive_source(tmp_path):
    real_archive = tmp_path / "real.zip"
    _zip(real_archive, [("file.txt", b"hello", {})])
    link = tmp_path / "link.zip"
    try:
        link.symlink_to(real_archive)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are unavailable on this Windows test host")

    with pytest.raises(ArchiveMemberRejected):
        ArchiveManifestInspector().inspect(link)


def test_manifest_inspects_7z_metadata_without_eager_extraction(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    member = tmp_path / "member.txt"
    member.write_text("hello", encoding="utf-8")
    archive_path = tmp_path / "files.7z"
    with py7zr.SevenZipFile(archive_path, "w") as archive:
        archive.write(member, arcname="member.txt")

    manifest = ArchiveManifestInspector().inspect(archive_path)

    assert manifest.archive_type == "7z"
    assert manifest.status == "ok"
    assert [item.path for item in manifest.members] == ["member.txt"]
    assert manifest.members[0].status == "ok"
    assert manifest.members[0].size == 5
    assert manifest.expanded_bytes == 5


def test_manifest_rejects_encrypted_7z_without_requesting_a_password(tmp_path):
    py7zr = pytest.importorskip("py7zr")
    member = tmp_path / "member.txt"
    member.write_text("secret", encoding="utf-8")
    archive_path = tmp_path / "encrypted.7z"
    with py7zr.SevenZipFile(
        archive_path, "w", password="test-password", header_encryption=True
    ) as archive:
        archive.write(member, arcname="member.txt")

    manifest = ArchiveManifestInspector().inspect(archive_path)

    assert manifest.status == "encrypted_archive"
    assert not manifest.members or all(
        item.status == "rejected_encrypted" for item in manifest.members
    )


def test_zip_manifest_member_order_is_deterministic(tmp_path):
    archive_path = tmp_path / "unordered.zip"
    _zip(
        archive_path,
        [("z.txt", b"z", {}), ("a.txt", b"a", {}), ("m.txt", b"m", {})],
    )

    first = ArchiveManifestInspector().inspect(archive_path)
    second = ArchiveManifestInspector().inspect(archive_path)

    assert [item.path for item in first.members] == ["a.txt", "m.txt", "z.txt"]
    assert first.to_dict() == second.to_dict()
