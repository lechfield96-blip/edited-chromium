import json
import re
from pathlib import Path

ENCODING = 'utf-8'


def apply_source_tweaks(
    source_tree: Path,
    cache_size_bytes: int = 1073741824,       # 1 GB
    media_cache_size_bytes: int = 536870912   # 512 MB
):
    print('[custom_tweaks] Applying performance flags, user data picker, anti-freeze cache, and no-policy tweaks...')

    # 1. Inject Default Flags + User-Selectable Data Folder in chrome_main_delegate.cc
    main_delegate = source_tree / 'chrome' / 'app' / 'chrome_main_delegate.cc'
    if main_delegate.exists():
        content = main_delegate.read_text(encoding=ENCODING)
        extra_includes = (
            '#include <fstream>\n'
            '#include <string>\n'
            '#include "base/path_service.h"\n'
            '#include "base/files/file_path.h"\n'
            '#if BUILDFLAG(IS_WIN)\n'
            '#include <windows.h>\n'
            '#include <shlobj.h>\n'
            '#endif\n'
        )
        if '<shlobj.h>' not in content:
            content = extra_includes + content

        pattern = r'((?:const\s+)?base::CommandLine\*\s+command_line\s*=\s*base::CommandLine::ForCurrentProcess\(\);)'
        flags_code = f'''\\1
  {{
    auto* cmd = base::CommandLine::ForCurrentProcess();
    if (!cmd->HasSwitch("no-proxy-server"))
      cmd->AppendSwitch("no-proxy-server");
    if (!cmd->HasSwitch("disk-cache-size"))
      cmd->AppendSwitchASCII("disk-cache-size", "{cache_size_bytes}");
    if (!cmd->HasSwitch("media-cache-size"))
      cmd->AppendSwitchASCII("media-cache-size", "{media_cache_size_bytes}");
    if (!cmd->HasSwitch("enable-zero-copy"))
      cmd->AppendSwitch("enable-zero-copy");
    if (!cmd->HasSwitch("ignore-gpu-blocklist"))
      cmd->AppendSwitch("ignore-gpu-blocklist");
    if (!cmd->HasSwitch("use-angle"))
      cmd->AppendSwitchASCII("use-angle", "d3d11");

#if BUILDFLAG(IS_WIN)
    if (!cmd->HasSwitch("user-data-dir") && !cmd->HasSwitch("type")) {{
      base::FilePath exe_dir;
      if (base::PathService::Get(base::DIR_EXE, &exe_dir)) {{
        base::FilePath cfg_file = exe_dir.Append(FILE_PATH_LITERAL("user_data_path.txt"));
        std::wstring custom_dir;
        std::wifstream infile(cfg_file.value());
        if (infile.is_open()) {{
          std::getline(infile, custom_dir);
          while (!custom_dir.empty() && (custom_dir.back() == L'\\r' || custom_dir.back() == L'\\n' || custom_dir.back() == L' '))
            custom_dir.pop_back();
        }}
        if (custom_dir.empty()) {{
          BROWSEINFOW bi = {{0}};
          bi.lpszTitle = L"Choose a User Data folder (Cancel for default):";
          bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_USENEWUI;
          LPITEMIDLIST pidl = SHBrowseForFolderW(&bi);
          if (pidl != nullptr) {{
            wchar_t chosen_path[MAX_PATH];
            if (SHGetPathFromIDListW(pidl, chosen_path)) {{
              custom_dir = chosen_path;
              std::wofstream outfile(cfg_file.value());
              if (outfile.is_open())
                outfile << custom_dir;
            }}
            CoTaskMemFree(pidl);
          }}
        }}
        if (!custom_dir.empty()) {{
          base::FilePath resolved_dir(custom_dir);
          if (!resolved_dir.IsAbsolute())
            resolved_dir = exe_dir.Append(resolved_dir);
          cmd->AppendSwitchPath("user-data-dir", resolved_dir);
        }}
      }}
    }}
#endif
  }}'''
        if 'no-proxy-server' not in content:
            new_content, count = re.subn(pattern, flags_code, content, count=1)
            if count > 0:
                main_delegate.write_text(new_content, encoding=ENCODING)

    # 2. Anti-Freeze Patch: Smooth disk cache eviction thresholds
    simple_index = source_tree / 'net' / 'disk_cache' / 'simple' / 'simple_index.cc'
    if simple_index.exists():
        content = simple_index.read_text(encoding=ENCODING)
        content = re.sub(r'kEvictionLowWaterMark\s*=\s*0\.\d+f?\s*;', 'kEvictionLowWaterMark = 0.80f;', content)
        content = re.sub(r'kEvictionHighWaterMark\s*=\s*0\.\d+f?\s*;', 'kEvictionHighWaterMark = 0.95f;', content)
        simple_index.write_text(content, encoding=ENCODING)

    # 3. Disable Windows GPO / Registry Policies (keep default branding intact)
    for rel_path in [
        Path('chrome/install_static/chromium_install_modes.h'),
        Path('chrome/install_static/chromium_install_modes.cc'),
    ]:
        target_file = source_tree / rel_path
        if target_file.exists():
            content = target_file.read_text(encoding=ENCODING)
            content = content.replace(
                'L"Software\\\\Policies\\\\Chromium"',
                'L"Software\\\\Chromium\\\\DisabledPolicies"'
            )
            target_file.write_text(content, encoding=ENCODING)


def write_initial_prefs(out_dir: Path):
    initial_prefs = {
        "distribution": {
            "skip_first_run_ui": True,
            "import_bookmarks": False,
            "import_history": False
        },
        "webrtc": {
            "ip_handling_policy": "disable_non_proxied_udp"
        },
        "profile": {
            "cookie_controls_mode": 1
        },
        "net": {
            "network_prediction_options": 2
        },
        "background_mode": {
            "enabled": False
        }
    }
    (out_dir / 'initial_preferences').write_text(
        json.dumps(initial_prefs, indent=2), encoding=ENCODING
    )
