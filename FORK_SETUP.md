# Fork setup / Настройка форка

This fork builds the custom app **Teletext** and GitHub Actions simulator builds.
Этот форк собирает приложение **Teletext** и simulator-сборки в GitHub Actions.

## What this change adds / Что добавлено

- `build-system/fork_simulator_configuration.json` — конфигурация форка. Исходный `template_minimal_development_configuration.json` не менялся.
- Display name **Teletext** (`app_name` in the fork JSON). Bazel reads `telegram_app_name` for `CFBundleDisplayName` / `CFBundleName`. Official configs without `app_name` still default to Telegram.
- Bundle prefix `org.1c04b55eb927a771` (`openssl rand -hex 8` по README). Bundle ID: `org.1c04b55eb927a771.Teletext`.
- `api_id` / `api_hash` в шаблоне — токены `TELEGRAM_API_ID` и `TELEGRAM_API_HASH`, не настоящие ключи.
- `build-system/Make/PrepareForkSimulatorBuild.py` подставляет секреты (или placeholder `0` / 32 нуля для проверки компиляции) и собирает fake-профили под bundle ID форка. Штатный `build-system/fake-codesigning` привязан к `ph.telegra.Telegraph` и Team ID Telegram, поэтому профили генерируются заново; сертификаты берутся из `fake-codesigning`.
- Workflow `.github/workflows/ios-simulator-build.yml`: ручной запуск, runner `xcode-27` (macOS 27 + Xcode 27.1 из `versions.json`), checkout с submodule, Bazel disk cache, `Make.py --overrideXcodeVersion build --disableProvisioningProfiles --configuration=debug_sim_arm64`.
- `Make.py build` теперь принимает `--disableProvisioningProfiles` (раньше флаг был только у `generateProject`).
- Internal Bazel targets stay `Telegram` / `Telegram/Telegram` so the build graph and upstream merges stay stable. The IPA is still `bazel-bin/Telegram/Telegram.ipa`.

`macos-latest` сейчас указывает на macOS 26 / Xcode 26. Для этого дерева нужен `xcode-27`. Флаг `--overrideXcodeVersion` оставлен на случай другого patch-уровня Xcode.

## API credentials / Ключи API

1. Получите свои `api_id` и `api_hash`: [https://core.telegram.org/api/obtaining_api_id](https://core.telegram.org/api/obtaining_api_id) (форма: [https://my.telegram.org/apps](https://my.telegram.org/apps)).
2. GitHub → репозиторий форка → **Settings → Secrets and variables → Actions → New repository secret**:
   - `TELEGRAM_API_ID`
   - `TELEGRAM_API_HASH`
3. Не коммитьте настоящие значения в JSON.

Локально:

```sh
export TELEGRAM_API_ID=...   # ваш api_id
export TELEGRAM_API_HASH=... # ваш api_hash
python3 build-system/Make/PrepareForkSimulatorBuild.py
python3 build-system/Make/Make.py \
  --overrideXcodeVersion \
  --cacheDir="$HOME/telegram-bazel-cache" \
  build \
  --configurationPath=build-input/fork-simulator-configuration.json \
  --codesigningInformationPath=build-input/fork-fake-codesigning \
  --disableProvisioningProfiles \
  --configuration=debug_sim_arm64 \
  --buildNumber=1
```

Без секретов workflow всё равно запускает компиляцию с placeholder-значениями. Такое приложение не войдёт в аккаунт Telegram.

Xcode-проект для симулятора:

```sh
python3 build-system/Make/PrepareForkSimulatorBuild.py
python3 build-system/Make/Make.py \
  --overrideXcodeVersion \
  --cacheDir="$HOME/telegram-bazel-cache" \
  generateProject \
  --configurationPath=build-input/fork-simulator-configuration.json \
  --codesigningInformationPath=build-input/fork-fake-codesigning \
  --disableProvisioningProfiles
```

## How to start the macOS build / Как запустить сборку

1. Откройте вкладку **Actions** форка.
2. Выберите **Teletext iOS Simulator build**.
3. **Run workflow** → ветка → **Run workflow**.

Первая сборка долгая: submodule (включая WebRTC), Bazel 9.2.0 и полная компиляция цели `Telegram/Telegram` (это внутреннее имя Bazel, на устройстве приложение называется Teletext). Повторные запуски используют кэш. На стандартном GitHub-hosted runner может не хватить диска или времени; тогда нужен larger runner (`xcode-27-xlarge`) или своя машина.

Относительный submodule `../tgcalls.git` на форке указывает не туда; workflow переписывает его на `https://github.com/TelegramMessenger/tgcalls.git`.

## App name, bundle ID, icon / Имя, Bundle ID, иконка

Правила Telegram: [README.md](README.md). Приложение форка называется **Teletext**, не Telegram. Стандартный логотип (белый самолётик в синем круге) пока не заменён — иконку можно поменять позже. Нужны свои `api_id`/`api_hash`, соблюдение [security guidelines](https://core.telegram.org/mtproto/security_guidelines) и публикация исходников форка.

| What | Where |
| --- | --- |
| Display name | `app_name` in `build-system/fork_simulator_configuration.json` (сейчас `Teletext`). Bazel подставляет его в `Telegram/BUILD` (`TelegramInfoPlist`, `AppNameInfoPlist`, extension `CFBundleName`) |
| Localized display name | `Telegram/Telegram-iOS/ko.lproj/InfoPlist.strings` and `ar.lproj/InfoPlist.strings` (`CFBundleDisplayName`) |
| Bundle ID | `bundle_id` in `build-system/fork_simulator_configuration.json`, then re-run `PrepareForkSimulatorBuild.py` |
| URL scheme | `app_specific_url_scheme` in the same JSON |
| Home screen icon | `Telegram/Telegram-iOS/Telegram.icon/` (`Plane.svg` — стандартный самолётик). Custom icon can be swapped later; the Bazel resource folder name stays `Telegram.icon` |
| Alternate icons | `Telegram/Telegram-iOS/*.alticon/`, `AppIcons.xcassets`, `DefaultAppIcon.xcassets` |
| Device Team ID | `team_id` in the fork JSON (сейчас placeholder `FORKTEAM01`) |

После смены `bundle_id` или `team_id` снова запустите `PrepareForkSimulatorBuild.py`, иначе Make.py не сопоставит provisioning profiles.

Сборка на устройство по-прежнему требует настоящие сертификаты и профили Apple. Simulator-путь в этом PR для разработки и CI-проверки компиляции.
