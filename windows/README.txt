Stockfish Overlay 1.0.0  |  Windows x64

For offline study, training and explicitly permitted analysis only.
Engine assistance in restricted games is prohibited. This application is
unsigned. Keep Windows protections on. See THIRD_PARTY_NOTICES.md before
use, including the separate Microsoft runtime terms.
https://github.com/hastanelvan/stockfish-overlay/releases/tag/v1.0.0

Single EXE

Verify Stockfish-Overlay-1.0.0-windows-x64.exe against the trusted
SHA256SUMS. Double-click it to open the
compact automatic tracker with Stockfish 19 included. Choose the authorized
display or start with the one shown. Keep Standard opening enabled for a
fresh game. Turn it off for a later return to the starting layout.
Pause and Resume keep the session. Re-detect checks the visible position
again. If a gap cannot be verified, confirm the missing fields from the
recording. Earlier moves stay in their own section. Open Settings for
history, diagnostics, New game and advanced options.

The EXE checks a private copy of its files in %LOCALAPPDATA%\OverlayLab\Portable
on a local fixed drive. Keep space for this copy. The EXE accepts --study
for offline study and --manual for manual practice. To use replacement
libraries, use the accompanying portable ZIP and the procedure in the notices.

Portable ZIP

1. Check the archive SHA-256 against a trusted copy of the checksum file.
2. Extract the entire ZIP to a new, short, local folder with write access.
   Retain app, runtime, engine and licenses alongside Stockfish Overlay.exe.
3. Open Stockfish Overlay.exe. The study board works offline. It starts with
   the included Stockfish 19 engine. No Python installation or account is needed.
4. Use TR or EN at the top to change the interface language.
   Try the Italian Game example, paste a complete FEN or open a PGN or saved
   study. For an image, check the orientation, turn and any missing rights.
   A screenshot alone cannot establish all move history.
5. Save your work explicitly. Keep your .sfo, PGN and FEN files outside this
   application folder. Use .sfo for the active game, variation and cursor.

The score is always from White's perspective. Positive favours White.
M3 means White can force mate in three moves. -M3 favours Black.
Green, orange and red show the engine's first, second and third choices for
the side to move. A lower rank does not mean the move is a mistake.
The bar is a display scale. It does not measure winning probability.

The study board does not capture the desktop. For authorized practice only,
the ZIP launcher accepts --manual and --tracking to open practice tools. Select
a source deliberately. A display source can include other windows. Clear
unrelated content and confirm that the selected environment permits analysis.
The --self-test argument uses a temporary directory and offscreen rendering.
Exit code 0 means the diagnostic succeeded. It does not test desktop layout.

Settings, optional piece templates and practice histories stay under
%LOCALAPPDATA%\OverlayLab\StockfishOverlay and per-user settings. The portable
program carries its own runtime. Personal settings are local to the user.
Close it before replacing the program folder. Preserve any saved studies.
If a component is missing, extract a verified copy in a new folder. Do not
download loose DLLs or disable antivirus or Smart App Control.

Read LICENSE, THIRD_PARTY_NOTICES.md and licenses before any distribution.
The combined application uses python-chess under GPLv3 and dynamically linked Qt, PySide and
Shiboken under LGPLv3. On 27 December 2026 the build applied Qt's font
loading fix and adapted Shiboken's source embedding. You can replace the
compatible libraries. See THIRD_PARTY_NOTICES.md for changes, source
information, terms and the portable replacement procedure. The release's
Stockfish-Overlay-1.0.0-sources.zip includes the corresponding application
and Stockfish sources, the network, dependencies and build scripts.
The single EXE extracts the notices and license files with the program.

Türkçe  |  Stockfish Overlay 1.0.0  |  Windows x64

Yalnızca çevrimdışı çalışma, eğitim ve açıkça izin verilen analiz için
kullanın. Motor desteğinin yasak olduğu oyunlarda kullanmayın. Bu sürüm
imzasızdır. Windows korumalarını açık tutun. Kullanmadan önce ayrı
Microsoft çalışma zamanı koşulları için THIRD_PARTY_NOTICES.md dosyasını okuyun.

Tek EXE

EXE dosyasının SHA-256 değerini güvenilir SHA256SUMS ile karşılaştırın.
Çift tıklayın. Küçük takip penceresi Stockfish 19 ile açılır. İzin verilen
ekranı seçin veya gösterilen ekranda takibi başlatın. Yeni bir oyun için
Standart açılış seçili kalsın. Kayıtta başlangıç dizilimine sonradan
dönüyorsanız bu seçeneği kapatın. Duraklatıp devam ettiğinizde oturum
korunur. Yeniden algıla, görünen konumu tekrar denetler. Eksik hamleler
doğrulanamıyorsa yalnızca sorulan bilgileri kayıttan kontrol edip girin.
Önceki hamleler ayrı bir bölümde saklanır. Geçmiş, tanılama, Yeni oyun
ve gelişmiş seçenekler için Ayarlar'ı açın.

EXE, %LOCALAPPDATA%\OverlayLab\Portable altındaki kopyasını her açılışta
doğrular. Yerel sabit diskte bu kopya için yer ayırın. Çevrimdışı çalışma
için --study, elle analiz için --manual kullanabilirsiniz. Kütüphaneleri
değiştirmek için eşleşen taşınabilir ZIP'i ve lisans yönergelerini kullanın.

Taşınabilir ZIP

Arşivin SHA-256 değerini güvenilir bir kopyayla karşılaştırın. ZIP'in tamamını
yeni ve kısa bir yerel klasöre çıkarın. Stockfish Overlay.exe dosyasını açın.
Stockfish 19 pakete dahildir. Python kurmanız veya hesap açmanız gerekmez.
Üstteki TR düğmesiyle Türkçeye geçin. İtalyan Açılışı örneğini deneyin.
FEN, PGN veya kaydettiğiniz bir çalışmayı açabilirsiniz. Görüntü içe aktarırken
tahta yönünü, hamle sırasını ve eksik hakları doğrulayın.

Pozitif puan Beyazın üstünlüğünü gösterir. M3, Beyazın üç hamlede zorunlu
matı olduğu anlamına gelir. -M3 Siyahın lehinedir. Yeşil, turuncu ve kırmızı,
hamle sırası kendisinde olan tarafın birinci, ikinci ve üçüncü seçeneklerini
gösterir. Üçüncü sıradaki hamle de iyi olabilir. Çubuk kazanma olasılığı
değildir. Çalışmanızı uygulama klasörü dışında .sfo olarak kaydedin.

Çalışma tahtası masaüstünü yakalamaz. İsteğe bağlı --manual ve --tracking
araçlarını yalnızca motor desteğine izin verilen ortamlarda kullanın.
Kişisel ayarlar ve antrenman geçmişi kullanıcı profilinizde saklanır.
Eksik dosya varsa tüm paketi doğrulanmış bir arşivden yeniden çıkarın.
Windows güvenlik önlemlerini devre dışı bırakmayın.

Paket GPL yazılımları ve LGPLv3 kapsamında dinamik olarak bağlanan Qt,
PySide ve Shiboken kütüphanelerini içerir. 27 Aralık 2026 tarihinde Qt
yazı tipi yükleme düzeltmesi uygulandı ve Shiboken kaynak gömme işlemi
uyarlandı. Uyumlu kütüphaneleri değiştirebilirsiniz. Kaynaklar, koşullar ve
değiştirme adımları için THIRD_PARTY_NOTICES.md ve licenses klasörüne bakın.
Uygulama ve Stockfish kaynak kodu, sinir ağı, bağımlılıklar ve derleme
betikleri sürüm sayfasındaki Stockfish-Overlay-1.0.0-sources.zip içindedir.
