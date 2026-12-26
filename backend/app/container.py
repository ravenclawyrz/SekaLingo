"""依赖装配（组合根）：构建全部服务并注入依赖。"""
from __future__ import annotations

from dataclasses import dataclass

from app.checklist_service import ChecklistService
from app.favorites_service import FavoritesService
from app.search_service import SearchService
from app.settings_service import SettingsService
from app.startup_service import StartupService
from app.update_service import DataUpdateService
from domain.matcher import Matcher
from domain.query_parser import QueryParser
from domain.scoring import RelevanceScorer
from infra.analysis import FugashiAnalyzer
from infra.checklist_resources import BuiltinChecklistLoader
from infra.dictionaries import (ContractionDictionary, HomophoneDictionary,
                                SimilarWordDictionary)
from infra.index import InvertedIndex
from infra.paths import AppPaths
from infra.stores import (ChecklistStore, FavoritesStore, PinnedStore,
                          SettingsStore, TranslationErrorStore)
from infra.story_db import StoryDatabase
from infra.updater import DataUpdater
from infra.speaker_names import load_speaker_names


def _load_main_characters(paths: AppPaths) -> list[dict]:
    import json
    try:
        return json.loads(
            (paths.resources_dir() / "main_characters.json").read_text(encoding="utf-8"))
    except Exception:
        return []


@dataclass
class Container:
    paths: AppPaths
    analyzer: FugashiAnalyzer
    parser: QueryParser
    story_db: StoryDatabase
    index: InvertedIndex
    search_service: SearchService
    favorites_service: FavoritesService
    translation_errors_store: TranslationErrorStore
    settings_service: SettingsService
    startup_service: StartupService
    update_service: DataUpdateService
    checklist_service: ChecklistService


def create_container(base_dir=None) -> Container:
    paths = AppPaths(base_dir)
    analyzer = FugashiAnalyzer()
    contraction = ContractionDictionary(paths.contractions_file())
    homophones = HomophoneDictionary(paths.resources_dir() / "homophones.json")
    similar = SimilarWordDictionary(paths.resources_dir() / "similar_words.json")
    parser = QueryParser(analyzer, contraction, homophones, similar)
    story_db = StoryDatabase(paths.story_db())
    index = InvertedIndex(paths.index_db())
    matcher = Matcher(index)
    scorer = RelevanceScorer()
    favorites_store = FavoritesStore(paths.favorites_db())
    translation_errors_store = TranslationErrorStore(paths.translation_errors_db())
    settings_store = SettingsStore(paths.settings_file())
    checklist_store = ChecklistStore(paths.checklists_db())
    pinned_store = PinnedStore(paths.pins_db())
    builtin_loader = BuiltinChecklistLoader(paths.checklists_dir())

    story_db.cache_stories()  # 预热 stories 元数据缓存（light_rows 免 JOIN，查询提速）

    search_service = SearchService(parser, matcher, scorer, story_db, favorites_store,
                                   analyzer, translation_errors_store,
                                   load_speaker_names(
                                       paths.resources_dir() / "speaker_names.json"),
                                   main_characters=_load_main_characters(paths))
    favorites_service = FavoritesService(favorites_store, story_db, search_service)
    settings_service = SettingsService(settings_store)
    startup_service = StartupService(story_db, index)
    update_service = DataUpdateService(DataUpdater(paths, analyzer), search_service)
    checklist_service = ChecklistService(checklist_store, builtin_loader, search_service,
                                        pinned_store)

    return Container(
        paths=paths, analyzer=analyzer, parser=parser,
        story_db=story_db, index=index,
        search_service=search_service, favorites_service=favorites_service,
        translation_errors_store=translation_errors_store,
        settings_service=settings_service, startup_service=startup_service,
        update_service=update_service, checklist_service=checklist_service,
    )
