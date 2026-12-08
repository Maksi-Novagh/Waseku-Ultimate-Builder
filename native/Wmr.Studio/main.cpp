// WUB Studio (WMR engine) — C++20 / C++/WinRT / WinUI 3 (unpackaged).
// The UI calls native Wmr.Core functions; it never runs Python scripts.
#include <windows.h>
// winmm's GetCurrentTime macro conflicts with WinRT animation interfaces.
#ifdef GetCurrentTime
#undef GetCurrentTime
#endif
#include <appmodel.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <wmr/Core.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cwchar>
#include <cwctype>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iterator>
#include <optional>
#include <set>
#include <string>
#include <vector>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Foundation.Collections.h>
#include <winrt/Windows.Graphics.h>
#include <winrt/Windows.UI.h>
#include <winrt/Windows.UI.Xaml.Interop.h>
#include <winrt/Microsoft.UI.Windowing.h>
#include <winrt/Microsoft.UI.Xaml.h>
#include <winrt/Microsoft.UI.Xaml.Controls.h>
// Required for the C++/WinRT definitions of ButtonBase::Click and
// ToggleButton::IsChecked/Checked/Unchecked (otherwise MSVC C3779).
#include <winrt/Microsoft.UI.Xaml.Controls.Primitives.h>
#include <winrt/Microsoft.UI.Xaml.Markup.h>
#include <winrt/Microsoft.UI.Xaml.Media.h>

extern "C" {
    HRESULT __stdcall MddBootstrapInitialize2(UINT32, PCWSTR,
        PACKAGE_VERSION, UINT32) noexcept;
    void __stdcall MddBootstrapShutdown() noexcept;
}

namespace x = winrt::Microsoft::UI::Xaml;
namespace ctl = winrt::Microsoft::UI::Xaml::Controls;
namespace media = winrt::Microsoft::UI::Xaml::Media;
namespace fs = std::filesystem;
using namespace winrt;

namespace {
// Native Win32 startup breadcrumb log. It works before the XAML runtime is
// initialized and without a console, admin rights, or any Data Center access.
// Only phase names, HRESULTs and process IDs are recorded (no mod/save data).
void StartupTrace(std::wstring const& stage) noexcept {
    try {
        std::wstring line = L"[WMR Studio] " + stage + L"\r\n";
        OutputDebugStringW(line.c_str());

        wchar_t base[16384]{};
        const DWORD length = GetEnvironmentVariableW(
            L"LOCALAPPDATA", base, static_cast<DWORD>(std::size(base)));
        if (length == 0 || length >= std::size(base)) return;
        const auto directory = fs::path(base) / L"WMR" / L"Studio";
        std::error_code error;
        fs::create_directories(directory, error);
        if (error || fs::is_symlink(directory)) return;
        const auto logfile = directory / L"startup.log";
        if (fs::is_symlink(logfile)) return;

        HANDLE handle = CreateFileW(logfile.c_str(), GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, OPEN_ALWAYS,
            FILE_ATTRIBUTE_NORMAL, nullptr);
        if (handle == INVALID_HANDLE_VALUE) return;
        SYSTEMTIME now{};
        GetLocalTime(&now);
        wchar_t prefix[128]{};
        swprintf_s(prefix,
            L"%04u-%02u-%02u %02u:%02u:%02u pid=%lu ",
            now.wYear, now.wMonth, now.wDay, now.wHour, now.wMinute,
            now.wSecond, GetCurrentProcessId());
        const auto full = std::wstring(prefix) + stage + L"\r\n";
        const int chars = WideCharToMultiByte(CP_UTF8, 0,
            full.c_str(), static_cast<int>(full.size()),
            nullptr, 0, nullptr, nullptr);
        if (chars > 0 && chars < 32768) {
            std::string utf8(static_cast<std::size_t>(chars), '\0');
            WideCharToMultiByte(CP_UTF8, 0, full.c_str(),
                static_cast<int>(full.size()), utf8.data(),
                chars, nullptr, nullptr);
            LARGE_INTEGER size{};
            if (GetFileSizeEx(handle, &size) && size.QuadPart > 256 * 1024) {
                // Keep only small local startup logs; never grow unbounded.
                SetFilePointer(handle, 0, nullptr, FILE_BEGIN);
                SetEndOfFile(handle);
            } else {
                SetFilePointer(handle, 0, nullptr, FILE_END);
            }
            DWORD written = 0;
            WriteFile(handle, utf8.data(),
                static_cast<DWORD>(utf8.size()), &written, nullptr);
        }
        CloseHandle(handle);
    } catch (...) {
        // Diagnostic logging must never prevent WMR Studio from starting.
    }
}
// A second Start/Run action must reactivate the existing window, rather
// than create a second Studio with competing settings and diagnostics.
// Mutex is scoped to the current Windows session AND executable path;
// different developer builds can run independently.
std::wstring OwnExecutablePath() {
    wchar_t path[32768]{};
    const DWORD chars = GetModuleFileNameW(
        nullptr, path, static_cast<DWORD>(std::size(path)));
    if (chars == 0 || chars >= std::size(path))
        return {};
    return std::wstring(path, chars);
}
class SingleStudioInstance final {
public:
    SingleStudioInstance() noexcept {
        try {
            const auto path = OwnExecutablePath();
            std::uint64_t hash = 14695981039346656037ull;
            for (wchar_t ch : path) {
                hash ^= static_cast<std::uint64_t>(std::towlower(ch));
                hash *= 1099511628211ull;
            }
            const auto name = L"Local\\WMR-Studio-" + std::to_wstring(hash);
            m_mutex = CreateMutexW(nullptr, FALSE, name.c_str());
            m_alreadyRunning =
                (m_mutex != nullptr && GetLastError() == ERROR_ALREADY_EXISTS);
        } catch (...) {
            // Single-instance convenience must not prevent normal startup.
        }
    }
    ~SingleStudioInstance() {
        if (m_mutex) CloseHandle(m_mutex);
    }
    SingleStudioInstance(SingleStudioInstance const&) = delete;
    SingleStudioInstance& operator=(SingleStudioInstance const&) = delete;
    bool AlreadyRunning() const noexcept { return m_alreadyRunning; }
private:
    HANDLE m_mutex = nullptr;
    bool m_alreadyRunning = false;
};

// Only activate a top-level window belonging to exactly this executable.
// Never raise another application's window based solely on its title.
bool RaiseExistingStudioWindow() noexcept {
    try {
        struct Lookup {
            std::wstring imagePath;
            HWND handle = nullptr;
        } lookup{OwnExecutablePath(), nullptr};
        if (lookup.imagePath.empty()) return false;
        EnumWindows([](HWND hwnd, LPARAM parameter) -> BOOL {
            auto* state = reinterpret_cast<Lookup*>(parameter);
            if (GetWindow(hwnd, GW_OWNER) != nullptr) return TRUE;
            DWORD processId = 0;
            GetWindowThreadProcessId(hwnd, &processId);
            if (processId == 0 || processId == GetCurrentProcessId())
                return TRUE;
            HANDLE process = OpenProcess(
                PROCESS_QUERY_LIMITED_INFORMATION, FALSE, processId);
            if (!process) return TRUE;
            wchar_t path[32768]{};
            DWORD length = static_cast<DWORD>(std::size(path));
            const BOOL matched = QueryFullProcessImageNameW(
                process, 0, path, &length) &&
                _wcsicmp(path, state->imagePath.c_str()) == 0;
            CloseHandle(process);
            if (!matched) return TRUE;
            // WinUI 3 can briefly report an empty MainWindowTitle. Accept a
            // visible top-level window from the same executable as fallback.
            wchar_t title[256]{};
            GetWindowTextW(hwnd, title, static_cast<int>(std::size(title)));
            if (wcsstr(title, L"WMR Studio") == nullptr &&
                !IsWindowVisible(hwnd))
                return TRUE;
            state->handle = hwnd;
            return FALSE;
        }, reinterpret_cast<LPARAM>(&lookup));

        if (!lookup.handle) return false;
        if (IsIconic(lookup.handle))
            ShowWindowAsync(lookup.handle, SW_RESTORE);
        else
            ShowWindowAsync(lookup.handle, SW_SHOW);
        if (!SetForegroundWindow(lookup.handle)) {
            // Foreground activation is OS-controlled; flash the taskbar
            // rather than bypass user foreground-lock preferences.
            FLASHWINFO flash{sizeof(FLASHWINFO), lookup.handle,
                             FLASHW_TRAY | FLASHW_TIMERNOFG, 2, 0};
            FlashWindowEx(&flash);
        }
        return true;
    } catch (...) {
        return false;
    }
}
std::wstring HresultText(HRESULT hr) {
    wchar_t result[24]{};
    swprintf_s(result, L"0x%08lX", static_cast<unsigned long>(hr));
    return result;
}
media::SolidColorBrush Color(uint8_t r, uint8_t g, uint8_t b) {
    return media::SolidColorBrush(Windows::UI::Color{255,r,g,b});
}
media::SolidColorBrush Foreground() { return Color(238,242,253); }
media::SolidColorBrush Muted() { return Color(165,178,205); }
media::SolidColorBrush Accent() { return Color(112,100,251); }
media::SolidColorBrush Surface() { return Color(23,29,44); }
media::SolidColorBrush Raised() { return Color(35,42,61); }
x::Thickness Pad(double all) { return x::Thickness{all,all,all,all}; }
x::Thickness Space(double a,double b,double c,double d) {
    return x::Thickness{a,b,c,d};
}
ctl::TextBlock Text(hstring value, double size=14, bool subdued=false) {
    auto t=ctl::TextBlock();
    t.Text(value); t.FontSize(size); t.TextWrapping(x::TextWrapping::Wrap);
    t.Foreground(subdued?Muted():Foreground()); return t;
}
ctl::StackPanel Stack(double gap=12) {
    auto s=ctl::StackPanel(); s.Spacing(gap); return s;
}
ctl::StackPanel Row(double gap=12) {
    auto s=Stack(gap); s.Orientation(ctl::Orientation::Horizontal); return s;
}
ctl::Border Card(x::UIElement const& child) {
    auto b=ctl::Border(); b.CornerRadius(x::CornerRadius{18,18,18,18});
    b.Padding(Pad(22)); b.Background(Surface());
    b.BorderThickness(Pad(1)); b.BorderBrush(Color(47,56,77));
    b.Child(child); return b;
}
ctl::Button Button(hstring title,std::function<void()> callback,bool accent=false) {
    auto b=ctl::Button(); b.Content(box_value(title));
    b.Padding(Space(16,10,16,10)); b.CornerRadius(x::CornerRadius{10,10,10,10});
    b.Background(accent?Accent():Raised()); b.Foreground(Foreground());
    b.Click([callback=std::move(callback)](auto&&,auto&&){callback();});
    return b;
}
void StartSteam() {
    if (reinterpret_cast<std::intptr_t>(ShellExecuteW(nullptr,L"open",
        L"steam://rungameid/4170200",nullptr,nullptr,SW_SHOW))<=32)
        MessageBoxW(nullptr,L"Steam indisponible.",L"WMR Studio",MB_OK|MB_ICONWARNING);
}
std::optional<std::wstring> PickGameFolder() {
    winrt::com_ptr<IFileOpenDialog> dialog;
    winrt::check_hresult(CoCreateInstance(
        CLSID_FileOpenDialog, nullptr, CLSCTX_INPROC_SERVER,
        IID_PPV_ARGS(dialog.put())));
    DWORD flags = 0;
    winrt::check_hresult(dialog->GetOptions(&flags));
    winrt::check_hresult(dialog->SetOptions(
        flags | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM));
    winrt::check_hresult(dialog->SetTitle(L"Choisir le dossier Data Center"));
    const auto hr = dialog->Show(nullptr);
    if (hr == HRESULT_FROM_WIN32(ERROR_CANCELLED)) return std::nullopt;
    winrt::check_hresult(hr);
    winrt::com_ptr<IShellItem> item;
    winrt::check_hresult(dialog->GetResult(item.put()));
    wchar_t* raw = nullptr;
    winrt::check_hresult(item->GetDisplayName(SIGDN_FILESYSPATH, &raw));
    if (!raw) throw wmr::Error("GAME_FOLDER_PICKER_EMPTY");
    std::wstring result{raw};
    CoTaskMemFree(raw);
    return result;
}

hstring SafeError(std::exception const& error) {
    std::wstring message = L"Erreur WMR : ";
    message += to_hstring(error.what()).c_str();
    return hstring{message};
}
}

struct StudioApp
    : x::ApplicationT<StudioApp,x::Markup::IXamlMetadataProvider> {
    StudioApp() {
        StartupTrace(L"StudioApp.constructor.enter");
        // RequestedTheme must be selected before the XAML tree starts.
        RequestedTheme(x::ApplicationTheme::Dark);
        StartupTrace(L"StudioApp.constructor.theme-ready");
    }
    x::Markup::IXamlType GetXamlType(
        Windows::UI::Xaml::Interop::TypeName const&){return nullptr;}
    x::Markup::IXamlType GetXamlType(hstring const&){return nullptr;}
    com_array<x::Markup::XmlnsDefinition> GetXmlnsDefinitions(){return {};}

    void OnLaunched(x::LaunchActivatedEventArgs const&) {
        StartupTrace(L"StudioApp.OnLaunched.enter");
        try {
            LoadSettings();
            StartupTrace(L"StudioApp.settings-read");
            m_window=x::Window();
            StartupTrace(L"StudioApp.window-created");
            m_window.Title(L"WUB — WMR Studio — Data Center");
            // Window sizing is cosmetic. Unsupported window resize must
            // never suppress the main UI.
            try {
                m_window.AppWindow().Resize(
                    Windows::Graphics::SizeInt32{1330,820});
                StartupTrace(L"StudioApp.window-resized");
            } catch (winrt::hresult_error const& ex) {
                StartupTrace(L"StudioApp.resize-skipped." + HresultText(ex.code()));
            }
            Build();
            StartupTrace(L"StudioApp.shell-built");
            Draw();
            StartupTrace(L"StudioApp.dashboard-rendered");
            m_window.Activate();
            StartupTrace(L"StudioApp.window-activated");
        } catch (winrt::hresult_error const& ex) {
            const auto code = HresultText(ex.code());
            StartupTrace(L"StudioApp.OnLaunched.WinRT-failure." + code);
            const auto message =
                L"WinUI 3 n'a pas pu ouvrir WMR Studio.\nHRESULT : " + code +
                L"\nConsultez %LOCALAPPDATA%\\WMR\\Studio\\startup.log";
            MessageBoxW(nullptr, message.c_str(),
                L"WMR Studio — erreur de démarrage", MB_OK | MB_ICONERROR);
            throw;
        } catch (std::exception const&) {
            StartupTrace(L"StudioApp.OnLaunched.Cpp-exception");
            MessageBoxW(nullptr,
                L"Erreur C++ avant l'ouverture de WMR Studio.\n"
                L"Consultez %LOCALAPPDATA%\\WMR\\Studio\\startup.log",
                L"WMR Studio — erreur de démarrage", MB_OK | MB_ICONERROR);
            throw;
        } catch (...) {
            StartupTrace(L"StudioApp.OnLaunched.unknown-exception");
            throw;
        }
    }
private:
    x::Window m_window{nullptr};
    ctl::StackPanel m_page{nullptr};
    ctl::StackPanel m_nav{nullptr};
    ctl::TextBlock m_footer{nullptr};
    ctl::TextBox m_gameField{nullptr},m_sourceField{nullptr};
    std::wstring m_game;
    std::wstring m_source;
    std::optional<wmr::Inventory> m_inventory;
    std::set<std::string> m_selected;
    hstring m_console=L"Les derniers diagnostics apparaîtront ici.";
    hstring m_profileResult=L"Exportez puis comparez deux profils WMR de manière privée.";
    std::wstring m_peerProfile;
    ctl::TextBox m_peerField{nullptr};
    int m_tab=0;
    static constexpr int tabs=8;
    static constexpr int pageIds[tabs]={0,1,2,3,4,7,8,9};
    static constexpr wchar_t const* names[tabs]={
        L"Vue générale",L"Mes mods",L"Workshop",L"Profils & Coop",
        L"Developer Center",L"Paramètres",L"À propos",L"Connexion au jeu"};

    fs::path SettingsFile() const {
        wchar_t folder[16384] = {};
        const auto count=GetEnvironmentVariableW(L"LOCALAPPDATA",folder,16384);
        if(count==0||count>=16384)
            throw wmr::Error("LOCALAPPDATA_UNAVAILABLE");
        return fs::path(folder)/"WMR"/"Studio"/"settings.json";
    }
    void LoadSettings() {
        // First-run discovery is read-only and optional. A moved or missing game
        // must never prevent WUB from displaying its Settings page.
        try {
            const auto found = wmr::DiscoverLocalDataCenter();
            if (found.value("found", false)) {
                m_game = to_hstring(found.at("game_dir").get<std::string>()).c_str();
                if (found.contains("workshop_dir") && found.at("workshop_dir").is_string())
                    m_source = to_hstring(found.at("workshop_dir").get<std::string>()).c_str();
            }
        } catch (...) {
            // Search failure is equivalent to an unconfigured installation.
        }
        try {
            const auto file=SettingsFile();
            if(!fs::is_regular_file(file)||wmr::IsUnsafePath(file))return;
            auto config=wmr::ReadJson(file,16384);
            if(config.value("schema","")!="wmr.studio.settings.v1")return;
            if(config.contains("game")&&config.at("game").is_string())
                m_game=to_hstring(config.at("game").get<std::string>()).c_str();
            if(config.contains("source")&&config.at("source").is_string())
                m_source=to_hstring(config.at("source").get<std::string>()).c_str();
        } catch(...) {
            // Settings are optional and never authorize code execution.
        }
    }
    void SaveSettings() {
        const auto file=SettingsFile();
        fs::create_directories(file.parent_path());
        if(wmr::IsUnsafePath(file)||wmr::IsUnsafePath(file.parent_path()))
            throw wmr::Error("UNSAFE_STUDIO_SETTINGS");
        const auto temp=file.parent_path()/"settings.new";
        if(wmr::IsUnsafePath(temp))throw wmr::Error("UNSAFE_SETTINGS_TEMP");
        wmr::Json config={
            {"schema","wmr.studio.settings.v1"},
            {"game",to_string(hstring(m_game))},
            {"source",to_string(hstring(m_source))}
        };
        {
            std::ofstream out(temp,std::ios::binary|std::ios::trunc);
            if(!out)throw wmr::Error("SETTINGS_WRITE_FAILED");
            out<<config.dump(2)<<"\n";
            if(!out)throw wmr::Error("SETTINGS_WRITE_FAILED");
        }
        if(!MoveFileExW(temp.c_str(),file.c_str(),
                         MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))
            throw wmr::Error("SETTINGS_SAVE_FAILED");
    }
    void Status(hstring value){ if(m_footer)m_footer.Text(value); }
    void Title(hstring value,hstring caption){
        auto heading=Stack(7);
        heading.Children().Append(Text(value,31));
        heading.Children().Append(Text(caption,14,true));
        heading.Margin(Space(0,0,0,12));
        m_page.Children().Append(heading);
    }
    void Build(){
        auto root=ctl::Grid();root.Background(Color(12,17,28));
        auto navCol=ctl::ColumnDefinition();
        navCol.Width(x::GridLength{255,x::GridUnitType::Pixel});
        auto bodyCol=ctl::ColumnDefinition();
        bodyCol.Width(x::GridLength{1,x::GridUnitType::Star});
        root.ColumnDefinitions().Append(navCol);
        root.ColumnDefinitions().Append(bodyCol);
        auto aside=Stack(16);aside.Padding(Space(20,30,18,24));
        aside.Background(Color(17,23,35));
        aside.Children().Append(Text(L"WUB  /  STUDIO",22));
        aside.Children().Append(Text(L"DATA CENTER  ·  APPID 4170200",10,true));
        m_nav=Stack(7);aside.Children().Append(m_nav);
        aside.Children().Append(Text(
            L"WORKSPACE\n\nC++20  ·  WinUI 3\n"
            L"Designer Room protégée\nAucun mod exécuté par cette interface",12,true));
        auto asideBorder=ctl::Border();asideBorder.Child(aside);
        asideBorder.BorderThickness(Space(0,0,1,0));
        asideBorder.BorderBrush(Color(43,52,71));
        root.Children().Append(asideBorder);

        auto frame=ctl::Grid();
        for(auto height:{75.0,-1.0,45.0}){
            auto row=ctl::RowDefinition();
            row.Height(height<0
                ? x::GridLength{1,x::GridUnitType::Star}
                : x::GridLength{height,x::GridUnitType::Pixel});
            frame.RowDefinitions().Append(row);
        }
        auto header=Row(18);header.Padding(Space(32,16,24,12));
        header.VerticalAlignment(x::VerticalAlignment::Center);
        header.Children().Append(Text(L"WUB Companion",21));
        header.Children().Append(Text(L"PREVIEW • NATIVE WINDOWS",11,true));
        header.Children().Append(Button(L"Lancer Data Center",[]{StartSteam();},true));
        frame.Children().Append(header);
        auto scroll=ctl::ScrollViewer();
        scroll.VerticalScrollBarVisibility(ctl::ScrollBarVisibility::Auto);
        m_page=Stack(18);m_page.Padding(Space(32,14,34,32));
        scroll.Content(m_page);ctl::Grid::SetRow(scroll,1);
        frame.Children().Append(scroll);
        auto footer=ctl::Border();footer.Background(Color(18,26,40));
        footer.Padding(Space(32,9,24,7));
        m_footer=Text(L"Préversion native C++ · Aucune installation automatique",12,true);
        footer.Child(m_footer);ctl::Grid::SetRow(footer,2);
        frame.Children().Append(footer);
        ctl::Grid::SetColumn(frame,1);root.Children().Append(frame);
        m_window.Content(root);
    }
    void Navigation(){
        m_nav.Children().Clear();
        for(int i=0;i<tabs;++i){
            const auto idx=pageIds[i];
            auto b=Button(names[i],[this,idx]{m_tab=idx;Draw();},idx==m_tab);
            b.MinHeight(45);b.HorizontalAlignment(x::HorizontalAlignment::Stretch);
            b.HorizontalContentAlignment(x::HorizontalAlignment::Left);
            m_nav.Children().Append(b);
        }
    }
    void Draw(){
        m_page.Children().Clear();Navigation();
        try{
            switch(m_tab){
                case 0:Dashboard();break;
                case 1:Mods();break;
                case 2:Workshop();break;
                case 3:Profiles();break;
                case 4:Developer();break;
                case 7:Settings();break;
                case 9:GameConnection();break;
                default:About();break;
            }
        }catch(std::exception const& e){
            Status(SafeError(e));
            m_page.Children().Append(Card(Text(SafeError(e),16)));
        }
    }
    void Dashboard(){
        Title(L"Tableau de bord",L"Votre environnement Data Center, au même endroit.");
        try {
            wmr::ValidateGame(fs::path(m_game));
        } catch (const std::exception&) {
            auto setup=Stack(12);
            setup.Children().Append(Text(L"Bienvenue dans WUB",25));
            setup.Children().Append(Text(
                L"Data Center n'a pas été trouvé automatiquement. "
                L"Configurez son dossier depuis les paramètres. "
                L"WUB reste utilisable sans installer de chargeur ni modifier le jeu.",15,true));
            setup.Children().Append(Button(L"Configurer Data Center",[this]{
                m_tab=7;Draw();
            },true));
            m_page.Children().Append(Card(setup));
            return;
        }
        const auto s=wmr::Preflight(fs::path(m_game));
        auto grid=ctl::Grid();
        for(int i=0;i<3;++i){
            auto col=ctl::ColumnDefinition();
            col.Width(x::GridLength{1,x::GridUnitType::Star});
            grid.ColumnDefinitions().Append(col);
        }
        std::array<std::pair<hstring,hstring>,3> items{{
            {s.value("reversible_loader_ready",false)?L"Prêt":L"Incomplet",L"Bootstrap Melon"},
            {s.value("wmr_host_installed",false)?L"Installé":L"Non installé",L"WMR Host"},
            {s.value("safe_mode",false)?L"Activé":L"Inactif",L"Safe Mode"}}};
        for(int i=0;i<3;++i){
            auto body=Stack(10);body.Children().Append(Text(items[i].second,13,true));
            body.Children().Append(Text(items[i].first,26));
            auto card=Card(body);card.Margin(Space(0,0,10,0));
            ctl::Grid::SetColumn(card,i);grid.Children().Append(card);
        }
        m_page.Children().Append(grid);
        if(s.value("alternate_proxy_conflict",false) ||
           s.value("third_party_loader_conflict",false)){
            auto blocked=Stack(9);
            blocked.Children().Append(Text(L"Installation non propre : chargeur tiers",19));
            blocked.Children().Append(Text(
                L"Un proxy DLL ou des fichiers résiduels d'un chargeur tiers "
                L"(par exemple OnlineFix64.dll, winmm.dllk) sont présents. "
                L"Ces fichiers ne prouvent pas qu'un chargeur est actif, "
                L"mais bloquent les essais MelonLoader. Ne les modifiez pas. "
                L"Utilisez une installation Steam séparée et autorisée.",13,true));
            blocked.Children().Append(Button(L"Voir le diagnostic",[this]{
                m_tab=9;Draw();
            }));
            m_page.Children().Append(Card(blocked));
        }
        auto intro=Stack(13);
        intro.Children().Append(Text(L"WUB : compagnon Data Center",22));
        intro.Children().Append(Text(
            L"Mods MelonLoader et WMR : inventaire, approbation et diagnostics. "
            L"La carte 3D hors ligne, le trainer et la boutique sont prévus, "
            L"mais ne sont pas encore implémentés.",14,true));
        auto buttons=Row();
        buttons.Children().Append(Button(L"Explorer les mods",[this]{m_tab=1;Draw();},true));
        buttons.Children().Append(Button(L"Developer Center",[this]{m_tab=4;Draw();}));
        buttons.Children().Append(Button(L"Connexion Data Center",[this]{m_tab=9;Draw();}));
        intro.Children().Append(buttons);m_page.Children().Append(Card(intro));
        m_page.Children().Append(Card(Text(
            L"Sécurité : aucune DLL n'est exécutée pendant l'analyse. "
            L"Les dossiers Workshop ne prouvent pas encore un abonnement Steam valide.",14,true)));
    }
    void Scan(){
        try{
            m_inventory=wmr::Scan(fs::path(m_source));
            m_selected.clear();
            Status(L"Analyse native terminée : "+
                to_hstring(std::to_string(m_inventory->packages.size()))+L" mods WMR.");
            Draw();
        }catch(std::exception const& e){Status(SafeError(e));}
    }
    void Approve(){
        if(!m_inventory||m_selected.empty()){
            Status(L"Sélectionnez au moins un package compatible.");return;
        }
        if(MessageBoxW(nullptr,
            L"Approuver ces packages ?\n\nUne DLL C# dispose des droits de votre utilisateur. "
            L"La sélection remplacera le verrou actif pour cette source.\n\nContinuer ?",
            L"Approbation explicite WMR",
            MB_YESNO|MB_ICONWARNING|MB_DEFBUTTON2)!=IDYES)return;
        try{
            const std::vector<std::string> ids(m_selected.begin(),m_selected.end());
            auto status=wmr::ApplyApproval(fs::path(m_game),*m_inventory,ids,true);
            Status(L"Approbation enregistrée : "+
                to_hstring(std::to_string(status.at("approved_mods").get<int>()))+L" mods.");
        }catch(std::exception const& e){Status(SafeError(e));}
    }
    void Mods(){
        Title(L"Mes mods",L"Inventaire des mods/plugins MelonLoader et des packages WMR.");
        auto legacy=Stack(8);
        legacy.Children().Append(Text(L"Mods et plugins MelonLoader",20));
        try {
            const auto report=wmr::InspectExistingLegacy(fs::path(m_game));
            const auto& files=report.at("files");
            legacy.Children().Append(Text(
                L"Mods : "+to_hstring(std::to_string(report.at("mods_file_count").get<int>()))+
                L"  |  Plugins : "+to_hstring(std::to_string(report.at("plugins_file_count").get<int>())),15));
            if(files.empty())
                legacy.Children().Append(Text(
                    L"Aucune DLL trouvée dans les dossiers Mods et Plugins du jeu.",13,true));
            std::size_t displayed=0;
            for(const auto& item:files){
                if(displayed++ >= 40) break;
                legacy.Children().Append(Text(
                    to_hstring(item.at("folder").get<std::string>()+" / "+
                               item.at("filename").get<std::string>()),13,true));
            }
            if(files.size()>40)
                legacy.Children().Append(Text(
                    L"Liste limitée à 40 DLL. Consultez le diagnostic pour les autres.",12,true));
            legacy.Children().Append(Text(
                L"Inventaire des fichiers uniquement : WUB ne certifie pas "
                L"la compatibilité ni la sécurité de ces DLL.",12,true));
        } catch(const std::exception&) {
            legacy.Children().Append(Text(
                L"Jeu absent ou non configuré. Sélectionnez son dossier dans Paramètres.",13,true));
            legacy.Children().Append(Button(L"Configurer Data Center",[this]{
                m_tab=7;Draw();
            }));
        }
        m_page.Children().Append(Card(legacy));
        auto tools=Row();
        auto scanButton=Button(L"Scanner les packages WMR",[this]{Scan();},true);
        scanButton.IsEnabled(!m_source.empty());
        tools.Children().Append(scanButton);
        tools.Children().Append(Button(L"Approuver la sélection",[this]{Approve();}));
        m_page.Children().Append(tools);
        if(!m_inventory){
            m_page.Children().Append(Card(Text(
                L"Lancez un scan pour afficher les packages WMR locaux ou Workshop.",14,true)));
            return;
        }
        if(m_inventory->packages.empty())
            m_page.Children().Append(Card(Text(
                L"Aucun package au format WMR. Les anciens mods Melon ne sont pas supprimés.",14,true)));
        for(auto const& package:m_inventory->packages){
            auto row=Row(15);
            auto toggle=ctl::CheckBox();
            const auto id=package.itemId;
            toggle.IsChecked(box_value(m_selected.contains(id))
                .as<Windows::Foundation::IReference<bool>>());
            toggle.Checked([this,id](auto&&,auto&&){m_selected.insert(id);});
            toggle.Unchecked([this,id](auto&&,auto&&){m_selected.erase(id);});
            row.Children().Append(toggle);
            auto info=Stack(6);
            info.Children().Append(Text(to_hstring(package.name),18));
            info.Children().Append(Text(
                to_hstring(package.id+" · "+package.version+" · "+package.kind),12,true));
            info.Children().Append(Text(
                to_hstring("Item "+package.itemId+" · SHA256 "+package.sha256.substr(0,12)),11,true));
            row.Children().Append(info);
            m_page.Children().Append(Card(row));
        }
    }
    void Workshop(){
        Title(L"Workshop",L"Packages téléchargés par Steam, sans glisser-déposer manuel.");
        auto body=Stack(14);
        body.Children().Append(Text(L"Intégration Workshop",22));
        body.Children().Append(Text(
            L"La découverte des dossiers est native C++. "
            L"La vérification des abonnements via ISteamUGC reste prévue.",14,true));
        body.Children().Append(Text(L"Source active : "+hstring(m_source),12,true));
        body.Children().Append(Button(L"Scanner maintenant",[this]{Scan();m_tab=1;Draw();},true));
        m_page.Children().Append(Card(body));
        m_page.Children().Append(Card(Text(
            L"MelonLoader : les mods et plugins existants gardent leur phase de chargement initiale. "
            L"WMR ne rechargera pas leurs DLL à chaud.",14,true)));
    }
    void Profiles(){
        Title(L"Profils & Coop",L"Comparer les ensembles de mods sans toucher au multijoueur.");
        auto profile=Stack(11);
        profile.Children().Append(Text(L"Votre profil WMR",22));
        profile.Children().Append(Text(
            L"Exporte le verrou d'approbation actuel en supprimant le chemin Windows "
            L"privé. Le fichier contient les ID de mods, leurs versions et empreintes.",13,true));
        profile.Children().Append(Button(L"Exporter mon profil",[this]{
            try{
                const auto folder=SettingsFile().parent_path()/"profiles";
                fs::create_directories(folder);
                const auto stamp=std::to_wstring(
                    std::chrono::steady_clock::now().time_since_epoch().count());
                const auto file=folder/(L"wmr-profile-"+stamp+L".json");
                const auto result=wmr::ExportProfile(fs::path(m_game),file);
                m_profileResult=L"Profil créé : "+hstring(file.wstring())+
                    L"\nMods : "+to_hstring(std::to_string(result.at("mod_count").get<int>()))+
                    L"\nLes chemins privés ont été masqués.";
                Status(L"Profil WMR exporté localement.");
                Draw();
            }catch(std::exception const& e){Status(SafeError(e));}
        },true));
        m_page.Children().Append(Card(profile));

        auto coop=Stack(11);
        coop.Children().Append(Text(L"Comparer avec un autre joueur",22));
        coop.Children().Append(Text(
            L"Chemin d'un autre profil WMR exporté en JSON. "
            L"Cette comparaison ne garantit pas la compatibilité des vieux mods Melon "
            L"ni des comportements multijoueurs.",13,true));
        m_peerField=ctl::TextBox();
        m_peerField.Text(m_peerProfile);
        m_peerField.PlaceholderText(L"C:\\Users\\...\\wmr-profile-....json");
        coop.Children().Append(m_peerField);
        coop.Children().Append(Button(L"Comparer les versions",[this]{
            m_peerProfile=m_peerField.Text().c_str();
            try{
                const auto folder=SettingsFile().parent_path()/"profiles";
                fs::create_directories(folder);
                const auto stamp=std::to_wstring(
                    std::chrono::steady_clock::now().time_since_epoch().count());
                const auto mine=folder/(L"temp-compare-"+stamp+L".json");
                wmr::ExportProfile(fs::path(m_game),mine);
                wmr::Json report;
                try {
                    report=wmr::CompareProfiles(mine,fs::path(m_peerProfile));
                }catch(...){
                    std::error_code ec;fs::remove(mine,ec);throw;
                }
                std::error_code ec;fs::remove(mine,ec);
                m_profileResult=L"Différences : "+
                    to_hstring(std::to_string(report.at("difference_count").get<int>()))+
                    L"\n"+to_hstring(report.at("differences").dump(2));
                Status(L"Comparaison hors ligne terminée, sans modifier le jeu.");
                Draw();
            }catch(std::exception const& e){Status(SafeError(e));}
        }));
        auto log=ctl::TextBox();log.IsReadOnly(true);log.AcceptsReturn(true);
        log.MinHeight(120);log.MaxHeight(270);
        log.TextWrapping(x::TextWrapping::Wrap);log.Text(m_profileResult);
        coop.Children().Append(log);
        m_page.Children().Append(Card(coop));
    }
    void Developer(){
        Title(L"Developer Center",L"Logs locaux, compatibilité et diagnostics du runtime.");
        auto row=Row();
        row.Children().Append(Button(L"Inventorier Mods / Plugins",[this]{
            try{
                const auto stats=wmr::InspectExistingLegacy(fs::path(m_game));
                m_console=L"Mods (fichiers DLL) : "+
                    to_hstring(std::to_string(stats.at("mods_file_count").get<int>()))+
                    L"\nPlugins (fichiers DLL) : "+
                    to_hstring(std::to_string(stats.at("plugins_file_count").get<int>()))+
                    L"\nClassification PE Melon : pas encore portée en C++.";
                Draw();Status(L"Inventaire natif terminé. Aucune DLL exécutée.");
            }catch(std::exception const& e){Status(SafeError(e));}
        },true));
        row.Children().Append(Button(L"Diagnostic de démarrage",[this]{
            try{
                const auto report=wmr::DiagnoseStartup(fs::path(m_game));
                m_console=to_hstring(report.dump(2));Draw();
                Status(L"Diagnostic WMR lu en local, sans attribuer automatiquement un crash.");
            }catch(std::exception const& e){Status(SafeError(e));}
        }));
        row.Children().Append(Button(L"Lire Latest.log",[this]{
            try{
                auto path=fs::path(m_game)/"MelonLoader/Latest.log";
                if(!fs::is_regular_file(path)||wmr::IsUnsafePath(path))
                    throw wmr::Error("MELON_LOG_MISSING_OR_UNSAFE");
                std::ifstream input(path,std::ios::binary);
                auto size=fs::file_size(path);
                if(size>24000)input.seekg(static_cast<std::streamoff>(size-24000));
                std::string contents{std::istreambuf_iterator<char>{input},
                                     std::istreambuf_iterator<char>{}};
                if(contents.size()>10000)contents.erase(0,contents.size()-10000);
                m_console=to_hstring(contents);Draw();
                Status(L"Log lu localement, sans aucun téléversement.");
            }catch(std::exception const& e){Status(SafeError(e));}
        }));
        m_page.Children().Append(row);
        auto viewer=Stack(10);
        viewer.Children().Append(Text(L"Console de diagnostic",20));
        auto editor=ctl::TextBox();editor.IsReadOnly(true);editor.AcceptsReturn(true);
        editor.TextWrapping(x::TextWrapping::Wrap);editor.Text(m_console);
        editor.MinHeight(350);viewer.Children().Append(editor);
        m_page.Children().Append(Card(viewer));
    }
    void GameConnection(){
        Title(L"Connexion à Data Center",
              L"Lien local entre Studio et WMR Host — sans injection ni modification des sauvegardes.");
        try { wmr::ValidateGame(fs::path(m_game)); }
        catch (const std::exception&) {
            m_page.Children().Append(Card(Text(
                L"Dossier de Data Center absent ou invalide. "
                L"Choisissez un dossier valide dans Paramètres.",15,true)));
            m_page.Children().Append(Button(L"Ouvrir les paramètres",[this]{
                m_tab=7;Draw();
            },true));
            return;
        }
        const auto boot=wmr::Preflight(fs::path(m_game));
        wmr::Json bridge=wmr::Json::object();
        try { bridge=wmr::ReadGameBridgeStatus(fs::path(m_game)); }
        catch (const std::exception&) {
            // Invalid heartbeat: fail closed but still explain loader conflicts.
            bridge={{"connected",false},{"status_reason","INVALID_HOST_STATUS"}};
        }
        wmr::Json probe;
        try { probe=wmr::ReadGameProbeStatus(fs::path(m_game)); }
        catch (const std::exception&) {
            // A corrupted probe heartbeat must never hide Host diagnostics.
            probe={{"connected",false},{"status_reason","INVALID_PROBE_STATUS"}};
        }
        const auto gate=wmr::ExplainGameIntegrationGate(boot,probe,bridge);
        const auto gateCategory=gate.value("category",std::string{"UNKNOWN"});
        const bool connected=bridge.value("connected",false);
        const bool installed=bridge.value("host_installed",false);
        const bool safeMode=bridge.value("safe_mode",false);

        auto live=Stack(11);
        live.Children().Append(Text(
            connected?L"Data Center connecté":L"Data Center non connecté",25));
        live.Children().Append(Text(
            installed?L"Host WMR présent dans Mods/Wmr.Host":
                      L"Host WMR non installé. Une installation réversible est nécessaire.",14,true));
        live.Children().Append(Text(
            L"État : "+to_hstring(bridge.value("status_reason",std::string{"UNKNOWN"})),13,true));
        if(!boot.value("reversible_loader_ready",false)){
            live.Children().Append(Text(
                L"Bootstrap du jeu incomplet : "+to_hstring(
                    boot.value("blocker",std::string{"UNKNOWN"}))+
                L". Fermez le jeu et lancez le préflight en lecture seule "
                L"runtime/Test-WmrBootstrap.ps1 avant toute installation.",13,true));
        }
        if(connected){
            live.Children().Append(Text(
                L"PID : "+to_hstring(std::to_string(bridge.value("pid",0)))+
                L"  ·  Mods C# : "+to_hstring(std::to_string(bridge.value("managed_mods",0)))+
                L"  ·  Packs JSON : "+to_hstring(std::to_string(bridge.value("event_packs",0))),
                15));
            const std::wstring hubLabel = safeMode
                ? L"Safe Mode WMR actif"
                : std::wstring{L"Hub WMR dans le jeu : "} +
                  (bridge.value("hub_gui_ok",false) ? L"disponible" : L"indisponible");
            live.Children().Append(Text(hstring{hubLabel},13,true));
        }
        live.Children().Append(Text(
            L"Dernière demande : "+to_hstring(
                bridge.value("last_request_result",std::string{"NONE"})),12,true));
        auto probeStatus=Stack(6);
        probeStatus.Children().Append(Text(L"Diagnostic MelonLoader indépendant",18));
        probeStatus.Children().Append(Text(
            probe.value("connected",false)
                ? L"Sonde MelonLoader active dans Data Center (callbacks vérifiés)"
                : L"Sonde non connectée : "+to_hstring(
                    probe.value("status_reason",std::string{"UNKNOWN"})),13,true));
        probeStatus.Children().Append(Text(
            L"La sonde confirme seulement le chargement d'un mod et son "
            L"callback OnUpdate. Elle ne prouve PAS que le Host WMR est opérationnel.",12,true));
        live.Children().Append(probeStatus);

        auto row=Row();
        row.Children().Append(Button(L"Actualiser l'état",[this]{
            Draw();
            Status(L"État de Data Center et du Host WMR relu.");
        },true));
        auto reloadButton=Button(L"Charger / recharger les mods approuvés",[this]{
            if(MessageBoxW(nullptr,
                L"Demander au WMR Host de relire la liste des mods déjà approuvés ?\n"
                L"Cette opération peut exécuter des DLL C# autorisées par SHA-256.\n"
                L"Elle ne crée PAS de nouvelle autorisation.\n\nContinuer ?",
                L"WMR — rechargement dans Data Center",
                MB_YESNO|MB_ICONWARNING|MB_DEFBUTTON2)!=IDYES)return;
            try {
                const auto result=wmr::RequestGameApprovedRefresh(
                    fs::path(m_game),true);
                Status(L"Demande transmise à Data Center : "+
                    to_hstring(result.at("request_id").get<std::string>()));
                Draw();
            } catch(std::exception const& e){
                Status(SafeError(e));
            }
        });
        reloadButton.IsEnabled(connected && !safeMode);
        row.Children().Append(reloadButton);
        live.Children().Append(row);
        m_page.Children().Append(Card(live));

        // Do NOT surface copy-paste installation commands for a conflicted,
        // incomplete or unverified game. This UI is a diagnostic only; the
        // real game install opt-in remains in the reviewed CLI runbook.
        auto installation=Stack(11);
        installation.Children().Append(Text(L"Prochaine étape d'intégration",20));
        installation.Children().Append(Text(
            L"Diagnostic natif : "+to_hstring(gateCategory),13,true));
        if(gateCategory=="BLOCKED_FOREIGN_PROXY"){
            installation.Children().Append(Text(
                L"Installation bloquée : un chargeur tiers (winmm.dll ou "
                L"winhttp.dll) est présent. Ne le renommez pas, ne le supprimez "
                L"pas et n'essayez pas de le chaîner avec MelonLoader. "
                L"Pour tester WMR, utilisez une installation Steam propre "
                L"et autorisée, indépendante de celle-ci.",14,true));
        }else if(gateCategory=="BLOCKED_THIRD_PARTY_LOADER"){
            installation.Children().Append(Text(
                L"Fichiers résiduels d'un chargeur tiers détectés "
                L"(winmm.dllk, OnlineFix64.dll, OnlineFix.ini ou dlllist.txt). "
                L"Ils ne prouvent pas qu'un proxy est actif, mais cette "
                L"installation ne convient pas aux essais MelonLoader. "
                L"Ne renommez et ne supprimez aucun fichier. "
                L"Utilisez une autre installation Steam propre et autorisée.",14,true));
        }else if(gateCategory=="BOOTSTRAP_NOT_READY"){
            installation.Children().Append(Text(
                L"Bootstrap réversible non prêt. Aucun Host ne doit être "
                L"installé. Sur une installation Steam propre et autorisée, "
                L"vérifiez d'abord le démarrage de MelonLoader sans mods.",14,true));
        }else if(gateCategory=="STATUS_DIAGNOSTIC_UNAVAILABLE"){
            installation.Children().Append(Text(
                L"État de la sonde ou du Host invalide ou inaccessible. "
                L"Examinez les diagnostics locaux avant toute installation.",14,true));
        }else if(gateCategory=="INDEPENDENT_PROBE_CONNECTED"){
            installation.Children().Append(Text(
                L"La sonde MelonLoader communique avec le bon processus. "
                L"Cela ne valide pas le Host WMR. Fermez d'abord le jeu, "
                L"restaurez la sonde et vérifiez le reçu SHA-256 du Host "
                L"minimal avant un essai séparé.",14,true));
        }else if(gateCategory=="HOST_CONNECTED"){
            installation.Children().Append(Text(
                L"Le WMR Host répond depuis le processus Data Center. "
                L"Vous pouvez consulter les informations de connexion "
                L"ci-dessus. Aucun nouveau mod ne doit être installé "
                L"automatiquement.",14,true));
        }else if(gateCategory=="HOST_NOT_CONNECTED"){
            installation.Children().Append(Text(
                L"Les fichiers du Host sont présents, mais aucun heartbeat "
                L"valide n'est confirmé. Vérifiez le log et les erreurs "
                L"du Host ; ne relancez pas aveuglément une installation.",14,true));
        }else{
            installation.Children().Append(Text(
                L"Aucun callback de la sonde MelonLoader n'est vérifié. "
                L"Sur un jeu propre, effectuez d'abord le test indépendant "
                L"de la sonde avec restauration réversible.",14,true));
        }
        installation.Children().Append(Text(
            L"WUB ne peut pas vérifier vos droits Steam ni autoriser "
            L"automatiquement l'installation d'une DLL. Procédure complète : "
            L"docs/WUB_REAL_GAME_SMOKE.md et docs/WUB_HEADLESS_SMOKE.md.",12,true));
        installation.Children().Append(Button(L"Choisir une installation de test",[this]{
            m_tab=7;Draw();
        }));
        m_page.Children().Append(Card(installation));

        m_page.Children().Append(Card(Text(
            L"Protocole local v1 : état et commande de rechargement "
            L"des mods préalablement approuvés uniquement. Aucune commande "
            L"ne permet de modifier l'économie, le réseau SAN ou les sauvegardes.",13,true)));
    }
    void Settings(){
        Title(L"Paramètres",L"Chemins du jeu et actions de sécurité.");
        auto paths=Stack(11);
        paths.Children().Append(Text(L"Dossier de Data Center.exe",13,true));
        m_gameField=ctl::TextBox();m_gameField.Text(m_game);paths.Children().Append(m_gameField);
        paths.Children().Append(Button(L"Parcourir les dossiers...",[this]{
            try {
                const auto chosen=PickGameFolder();
                if (!chosen) return;
                m_gameField.Text(hstring(*chosen));
                const fs::path root(*chosen);
                const auto library=root.parent_path().parent_path().parent_path();
                const auto workshop=library / "steamapps/workshop/content/4170200";
                if (fs::is_directory(workshop) && !wmr::IsUnsafePath(workshop))
                    m_sourceField.Text(hstring(workshop.wstring()));
            } catch (const std::exception& e) { Status(SafeError(e)); }
        }));
        paths.Children().Append(Text(L"Workshop 4170200 ou UserData/Wmr/DevMods (facultatif)",13,true));
        m_sourceField=ctl::TextBox();m_sourceField.Text(m_source);paths.Children().Append(m_sourceField);
        paths.Children().Append(Button(L"Appliquer les chemins",[this]{
            const auto game=m_gameField.Text();
            const auto source=m_sourceField.Text();
            try{
                wmr::ValidateGame(fs::path(game.c_str()));
                if (!source.empty()) wmr::ValidatePackageRoot(fs::path(source.c_str()));
                const auto oldGame=m_game,oldSource=m_source;
                m_game=game.c_str();m_source=source.c_str();
                try { SaveSettings(); }
                catch(...) {
                    m_game=oldGame;m_source=oldSource;
                    throw;
                }
                m_inventory.reset();m_selected.clear();
                Status(L"Chemins enregistrés pour WUB.");
                m_tab=0;Draw();
            }catch(std::exception const& e){Status(SafeError(e));}
        },true));
        m_page.Children().Append(Card(paths));
        auto safe=Stack(12);safe.Children().Append(Text(L"Safe Mode WMR",20));
        safe.Children().Append(Text(
            L"Bloque les mods WMR au prochain démarrage. "
            L"Les anciennes DLL Melon restent indépendantes.",13,true));
        auto actions=Row();
        actions.Children().Append(Button(L"Activer",[this]{ChangeSafe(true);}));
        actions.Children().Append(Button(L"Désactiver",[this]{ChangeSafe(false);}));
        safe.Children().Append(actions);m_page.Children().Append(Card(safe));
    }
    void ChangeSafe(bool enabled){
        if(MessageBoxW(nullptr,
            enabled?L"Activer le Safe Mode WMR au prochain démarrage ?":
                    L"Désactiver le Safe Mode WMR ?",
            L"WMR Safe Mode",MB_YESNO|MB_ICONQUESTION)!=IDYES)return;
        try{
            wmr::SafeMode(fs::path(m_game),enabled,true);
            Status(enabled?L"Safe Mode activé. Redémarrage nécessaire.":
                           L"Safe Mode désactivé. Redémarrage nécessaire.");
        }catch(std::exception const& e){Status(SafeError(e));}
    }
    void About(){
        Title(L"À propos",L"WUB, compagnon Data Center non officiel. WMR en est le moteur de mods.");
        auto body=Stack(12);
        body.Children().Append(Text(L"Native first. Stable by design.",25));
        body.Children().Append(Text(
            L"C++20 et WinUI 3 pour le gestionnaire Windows. "
            L"WMR Host reste en C# sur notre bootstrap MelonLoader vérifié.",14,true));
        body.Children().Append(Text(
            L"Cette préversion n'authentifie pas encore les abonnements Steam, "
            L"ne porte pas le parseur NRBF historique ni la classification PE Melon en C++.",13,true));
        body.Children().Append(Button(L"GitHub",[]{
            ShellExecuteW(nullptr,L"open",
                L"https://github.com/Maksi-Novagh/Waseku-Ultimate-Builder",
                nullptr,nullptr,SW_SHOWNORMAL);
        },true));
        m_page.Children().Append(Card(body));
    }
};

int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int){
    StartupTrace(L"wWinMain.enter");
    SingleStudioInstance singleInstance;
    if (singleInstance.AlreadyRunning()) {
        StartupTrace(L"wWinMain.second-instance-detected");
        bool found = false;
        for (int attempt = 0; attempt < 15 && !found; ++attempt) {
            found = RaiseExistingStudioWindow();
            if (!found) Sleep(100);
        }
        StartupTrace(found ? L"wWinMain.existing-window-activated" :
                             L"wWinMain.existing-window-not-found");
        if (!found) {
            MessageBoxW(nullptr,
                L"Une autre instance de WMR Studio fonctionne deja.\n"
                L"Consultez la barre des taches, Alt+Tab ou le diagnostic WMR.",
                L"WMR Studio", MB_OK | MB_ICONINFORMATION);
        }
        return 0;
    }
    bool bootstrapInitialized = false;
    try{
        winrt::init_apartment(winrt::apartment_type::single_threaded);
        StartupTrace(L"wWinMain.COM-initialized");
        PACKAGE_VERSION minVersion{};
        // Windows App SDK 2.x: minor ignored for release 2+. Preflight
        // does not modify the game and only requests the installed runtime.
        auto hr=MddBootstrapInitialize2(0x00020000,L"",minVersion,0x0010);
        StartupTrace(L"wWinMain.bootstrap." + HresultText(hr));
        if(FAILED(hr)){
            MessageBoxW(nullptr,
                (L"Windows App SDK 2.x indisponible : " + HresultText(hr) +
                 L"\nVoir %LOCALAPPDATA%\\WMR\\Studio\\startup.log").c_str(),
                L"WMR Studio",MB_OK|MB_ICONERROR);
            return static_cast<int>(hr);
        }
        bootstrapInitialized = true;
        StartupTrace(L"wWinMain.Application.Start.enter");
        x::Application::Start([](auto&&){
            StartupTrace(L"wWinMain.application-factory.enter");
            winrt::make<StudioApp>();
            StartupTrace(L"wWinMain.application-factory.return");
        });
        StartupTrace(L"wWinMain.Application.Start.return");
        MddBootstrapShutdown();
        StartupTrace(L"wWinMain.exit.normal");
        return 0;
    }catch(winrt::hresult_error const& e){
        StartupTrace(L"wWinMain.WinRT-exception." + HresultText(e.code()));
        MessageBoxW(nullptr,
            (L"Erreur WinUI 3 : " + HresultText(e.code()) +
             L"\nVoir %LOCALAPPDATA%\\WMR\\Studio\\startup.log").c_str(),
            L"WMR Studio",MB_OK|MB_ICONERROR);
        if (bootstrapInitialized) MddBootstrapShutdown();
        return static_cast<int>(e.code());
    }catch(std::exception const&){
        StartupTrace(L"wWinMain.Cpp-exception");
        MessageBoxW(nullptr,L"Erreur native WMR Studio, voir startup.log.",
            L"WMR Studio",MB_OK|MB_ICONERROR);
        if (bootstrapInitialized) MddBootstrapShutdown();
        return 2;
    }catch(...){
        StartupTrace(L"wWinMain.unknown-exception");
        MessageBoxW(nullptr,L"Erreur de démarrage WinUI 3, voir startup.log.",
            L"WMR Studio",MB_OK|MB_ICONERROR);
        if (bootstrapInitialized) MddBootstrapShutdown();
        return 2;
    }
}
