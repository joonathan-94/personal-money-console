from __future__ import annotations

from money_console.config.settings import load_settings, load_user_settings, save_preferences


def test_new_user_does_not_inherit_the_preferences_of_another(isolated_paths, tmp_path) -> None:
    main = load_settings(isolated_paths, env_files=(), environ={})
    main = save_preferences(
        isolated_paths.config_file,
        main,
        {"ui": {"default_account_id": 7}, "security": {"lock_minutes": 30}},
    )

    own = load_user_settings(main, tmp_path / "users" / "user_2.toml")

    assert own.ui.default_account_id is None
    assert own.security.lock_minutes == 30


def test_each_section_is_saved_where_it_belongs(isolated_paths, tmp_path) -> None:
    main = load_settings(isolated_paths, env_files=(), environ={})
    user_file = tmp_path / "users" / "user_2.toml"
    own = load_user_settings(main, user_file)

    save_preferences(
        user_file,
        own,
        {"general": {"base_currency": "USD"}, "security": {"lock_minutes": 5}},
        system_file=isolated_paths.config_file,
    )

    shared = load_settings(isolated_paths, env_files=(), environ={})
    assert (shared.general.base_currency, shared.security.lock_minutes) == ("CLP", 5)
    assert load_user_settings(shared, user_file).general.base_currency == "USD"
