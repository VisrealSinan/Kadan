import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from api.database import build_engine, ensure_database_ready, get_engine
from api.orm_models.decisions import DecisionAnswer, ScoreQuestion
from api.orm_models.media import ImageSet
from api.orm_models.settings import ModelSetting


def _alembic_config() -> Config:
    api_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(api_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(api_dir / "migrations"))
    return cfg


class HikariSqliteDatabaseTests(unittest.TestCase):
    def test_alembic_migrations_and_orm_roundtrip_on_sqlite(self) -> None:
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "nested" / "hikari.db"
            url = f"sqlite:///{db_path}"
            get_engine.cache_clear()
            try:
                with patch.dict(
                    os.environ,
                    {"HIKARI_DATABASE_URL": url, "HIKARI_AUTO_MIGRATE": "true"},
                    clear=False,
                ):
                    ensure_database_ready()
                    self.assertTrue(db_path.is_file())
                    engine = build_engine(url)
                    try:
                        tables = set(inspect(engine).get_table_names())
                        self.assertNotIn("subscriptions", tables)
                        self.assertNotIn("capability_providers", tables)

                        with Session(engine) as session:
                            setting = ModelSetting(
                                label="Language",
                                type="LLM",
                                selected="inkling-2-mini-iq4-nl",
                                options=["inkling-2-mini-iq4-nl"],
                            )
                            score = ScoreQuestion(
                                key="quality",
                                instructions="Rate quality",
                                levels=["low", "high"],
                            )
                            answer = DecisionAnswer(
                                key="quality",
                                type="Score",
                                value="high",
                                confidence=0.95,
                                probabilities={"low": 0.05, "high": 0.95},
                            )
                            images = ImageSet(
                                id="img-1",
                                mode="Generate",
                                prompt="sunset",
                                aspect="square",
                                seeds=[1, 2],
                                meta="{}",
                            )
                            session.add_all([setting, score, answer, images])
                            session.commit()

                            loaded_setting = session.get(ModelSetting, setting.id)
                            self.assertIsNotNone(loaded_setting)
                            assert loaded_setting is not None
                            self.assertEqual(
                                loaded_setting.options, ["inkling-2-mini-iq4-nl"]
                            )

                            loaded_answer = session.get(DecisionAnswer, answer.id)
                            self.assertIsNotNone(loaded_answer)
                            assert loaded_answer is not None
                            self.assertEqual(
                                loaded_answer.probabilities, {"low": 0.05, "high": 0.95}
                            )
                    finally:
                        engine.dispose()
            finally:
                get_engine.cache_clear()

    def test_existing_sqlite_db_with_legacy_subscription_tables_upgrades_cleanly(
        self,
    ) -> None:
        with TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "legacy" / "hikari.db"
            url = f"sqlite:///{db_path}"
            get_engine.cache_clear()
            try:
                with patch.dict(
                    os.environ,
                    {"HIKARI_DATABASE_URL": url, "HIKARI_AUTO_MIGRATE": "true"},
                    clear=False,
                ):
                    command.upgrade(_alembic_config(), "0005")

                    engine = build_engine(url)
                    try:
                        tables_before = set(inspect(engine).get_table_names())
                        self.assertIn("subscriptions", tables_before)
                        self.assertIn("capability_providers", tables_before)

                        with Session(engine) as session:
                            setting = ModelSetting(
                                label="Language",
                                type="LLM",
                                selected="inkling-2-mini-iq4-nl",
                                options=["inkling-2-mini-iq4-nl"],
                            )
                            session.add(setting)
                            session.execute(
                                text(
                                    "INSERT INTO subscriptions (provider, credential) "
                                    "VALUES ('claude', 'tok_legacy'), ('codex', '{\"tokens\":{}}')"
                                )
                            )
                            session.execute(
                                text(
                                    "INSERT INTO capability_providers (capability, provider) "
                                    "VALUES ('language', 'claude'), ('image', 'codex')"
                                )
                            )
                            session.commit()
                            setting_id = setting.id
                    finally:
                        engine.dispose()

                    ensure_database_ready()
                    ensure_database_ready()

                    engine = build_engine(url)
                    try:
                        tables_after = set(inspect(engine).get_table_names())
                        self.assertNotIn("subscriptions", tables_after)
                        self.assertNotIn("capability_providers", tables_after)

                        with Session(engine) as session:
                            version = session.execute(
                                text("SELECT version_num FROM alembic_version")
                            ).scalar_one()
                            self.assertEqual(version, "0006")
                            loaded_setting = session.get(ModelSetting, setting_id)
                            self.assertIsNotNone(loaded_setting)
                            assert loaded_setting is not None
                            self.assertEqual(
                                loaded_setting.selected, "inkling-2-mini-iq4-nl"
                            )
                    finally:
                        engine.dispose()
            finally:
                get_engine.cache_clear()
