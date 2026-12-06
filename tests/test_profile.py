import zipfile

import pytest

from bot.profile import ProfileError, load_profile, profile_text


@pytest.fixture
def export(tmp_path):
    (tmp_path / "Profile.csv").write_text('\ufeffNotes: export\nFirst Name,Last Name,Headline,Summary,Geo Location\nAda,Lovelace,Developer,Engineer,London\n', encoding="utf-8")
    (tmp_path / "Positions.csv").write_text('Company Name,Title,Description,Started On,Finished On\nAcme,Developer,Built 3 systems,2020,2024\n', encoding="utf-8")
    (tmp_path / "Skills.csv").write_text('Name\nPython\n', encoding="utf-8")
    return tmp_path


def test_profile_directory_and_override(export):
    profile = load_profile({"profile": {"linkedin_export": str(export), "contact": {"email": "ada@example.com"}}})
    assert profile["name"] == "Ada Lovelace" and profile["skills"] == ["Python"]
    assert profile["positions"][0]["company"] == "Acme"
    assert profile["contact"]["email"] == "ada@example.com" and "0" in profile_text(profile)


def test_profile_zip(export, tmp_path):
    archive = tmp_path / "export.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for file in export.glob("*.csv"):
            z.write(file, file.name)
    assert load_profile({"profile": {"linkedin_export": str(archive)}})["name"] == "Ada Lovelace"


def test_profile_required_files(tmp_path):
    with pytest.raises(ProfileError):
        load_profile({"profile": {"linkedin_export": str(tmp_path)}})


def test_profile_cache_detects_changes(export):
    config = {"profile": {"linkedin_export": str(export)}}
    assert load_profile(config)["skills"] == ["Python"]
    (export / "Skills.csv").write_text("Name\nRust\n", encoding="utf-8")
    assert load_profile(config)["skills"] == ["Rust"]
