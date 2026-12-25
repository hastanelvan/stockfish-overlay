"""English interface strings and their Turkish translations."""
from functools import partial

from PySide6.QtWidgets import QPushButton


TURKISH = {
    # Offline study workspace
    'Offline study': 'Çevrimdışı çalışma',
    'Study': 'Çalışma',
    'Study settings': 'Çalışma ayarları',
    'New study': 'Yeni çalışma',
    'New': 'Yeni',
    'Open': 'Aç',
    'Open study, game or image': 'Çalışma, oyun veya görüntü aç',
    'Save': 'Kaydet',
    'Save or export': 'Kaydet veya dışa aktar',
    'Saved {}': '{} kaydedildi',
    'Discard': 'Vazgeç',
    'Cancel': 'İptal',
    'Apply': 'Uygula',
    'Unsaved study': 'Kaydedilmemiş çalışma',
    'Save changes before leaving this study?': 'Çalışmadan ayrılmadan önce değişiklikler kaydedilsin mi?',
    'Copy FEN': 'FEN kopyala',
    'FEN copied.': 'FEN kopyalandı.',
    'FEN exported. Save the study to keep the moves.': 'FEN dışa aktarıldı. Hamleleri korumak için çalışmayı kaydet.',
    'Import FEN': 'FEN içe aktar',
    'Complete FEN': 'Tam FEN',
    'Flip': 'Çevir',
    'Flip the board': 'Tahtayı çevir',
    'Go to start': 'Başa git',
    'Go to end': 'Sona git',
    'Previous position': 'Önceki konum',
    'Next position': 'Sonraki konum',
    'Enter a move · Nf3 or g1f3': 'Hamle gir · Nf3 veya g1f3',
    'Click a piece and its destination, or enter a move below the board.': 'Bir taşa ve hedef kareye tıkla veya tahtanın altına bir hamle gir.',
    'Move': 'Hamle',
    'Play': 'Oyna',
    'Select game': 'Oyun seç',
    'ANALYSIS': 'ANALİZ',
    'MOVES': 'HAMLELER',
    'Move history': 'Hamle geçmişi',
    'Open history': 'Geçmişi aç',
    'Try the example games': 'Örnek oyunları dene',
    'From White’s perspective': 'Beyazın bakış açısından',
    'Choose a continuation': 'Devam yolunu seç',
    'Starting layout detected. Assuming a new game. Use FEN to correct rights or clocks.': 'Başlangıç düzeni bulundu. Yeni oyun varsayıldı. Hakları veya sayaçları FEN ile düzeltebilirsin.',
    'Finishing import…': 'İçe aktarma tamamlanıyor…',
    '{} · Starting layout. Verify the pieces and new game assumptions.': '{} · Başlangıç düzeni. Taşları ve yeni oyun varsayımlarını doğrula.',
    'Explore lines': 'Varyantları incele',
    'Close': 'Kapat',
    'Current position': 'Mevcut konum',
    'Lines': 'Varyantlar',
    'Principal variation': 'Ana varyant',
    'Annotations': 'Açıklamalar',
    'No legal moves': 'Geçerli hamle yok',
    ' · Selected {} · Targets {}': ' · Seçili kare {} · Hedefler {}',
    'Variation {}': 'Varyant {}',
    'Main line': 'Ana varyant',
    'Use the arrow keys and Space to select a piece and destination. Escape cancels.': 'Taşı ve hedefi seçmek için yön tuşlarını ve Boşluk tuşunu kullan. Esc ile iptal et.',
    'Study board · {} · {}': 'Çalışma tahtası · {} · {}',
    'Empty': 'Boş',
    'White king': 'Beyaz şah',
    'Black king': 'Siyah şah',
    'White queen': 'Beyaz vezir',
    'Black queen': 'Siyah vezir',
    'White rook': 'Beyaz kale',
    'Black rook': 'Siyah kale',
    'White bishop': 'Beyaz fil',
    'Black bishop': 'Siyah fil',
    'White knight': 'Beyaz at',
    'Black knight': 'Siyah at',
    'White pawn': 'Beyaz piyon',
    'Black pawn': 'Siyah piyon',
    'Promotion': 'Terfi',
    'Queen': 'Vezir',
    'Rook': 'Kale',
    'Bishop': 'Fil',
    'Knight': 'At',
    'Continuation opened as a separate game. The recorded result is preserved.': 'Devam hamlesi ayrı bir oyunda açıldı. Kayıtlı sonuç korundu.',
    'Reading document…': 'Dosya okunuyor…',
    'Verify position': 'Konumu doğrula',
    'Check the pieces, orientation, side, rights and clocks. A picture cannot establish the full history.': 'Taşları, yönü, sırayı, hakları ve sayaçları kontrol et. Tüm geçmiş görüntüden anlaşılamaz.',
    'Use position': 'Konumu kullan',
    'Choose the bottom side': 'Alttaki rengi seç',
    'Choose the side to move': 'Hamle sırasını seç',
    'Orientation': 'Yön',
    'White at the bottom': 'Beyaz altta',
    'White evaluation · {}': 'Beyazın değerlendirmesi · {}',
    'Analyzing…': 'Analiz ediliyor…',
    'Ready · Depth {}': 'Hazır · Derinlik {}',
    'Pause': 'Duraklat',
    'Resume': 'Sürdür',
    'Engine unavailable': 'Motor kullanılamıyor',
    'Select a line to explore its first move.': 'İlk hamleyi incelemek için bir varyant seç.',
    'Select a trusted Stockfish executable for analysis. You can explore positions without an engine.': 'Analiz için güvenilir bir Stockfish dosyası seç. Konumları motorsuz da inceleyebilirsin.',
    'A draw can be claimed. Play may continue.': 'Beraberlik talep edilebilir. Oyun devam edebilir.',
    'Rank {} · {} · White {} · {}': '{}. sıra · {} · Beyaz {} · {}',
    'Play the first move on the study board.': 'İlk hamleyi çalışma tahtasında oyna.',
    'End of line': 'Varyant sonu',
    'Analysis is suspended. Resume to return to the last verified study.': 'Analiz durduruldu. Son doğrulanan çalışmaya dönmek için sürdür.',
    'Choose engine': 'Motor seç',
    'Choose an engine': 'Motor seç',
    'No analysis returned.': 'Analiz sonucu alınamadı.',
    'Finishing analysis…': 'Analiz sonlandırılıyor…',
    'Checkmate': 'Şah mat',
    'Stalemate': 'Pat',
    'Insufficient material': 'Yetersiz materyal',
    'Seventyfive moves': '75 hamle kuralı',
    'Fivefold repetition': 'Beş kez tekrar',
    'Settings': 'Ayarlar',
    'Settings could not be read. Defaults are in use.': 'Ayarlar okunamadı. Varsayılanlar kullanılıyor.',
    'Could not save settings: {}': 'Ayarlar kaydedilemedi: {}',
    'Board': 'Tahta',
    'Candidates': 'Aday hamleler',
    'Engine': 'Motor',
    'Dark theme': 'Koyu tema',
    'Show evaluation bar': 'Değerlendirme çubuğunu göster',
    'Place the bar on the right': 'Çubuğu sağa yerleştir',
    'Bar width': 'Çubuk genişliği',
    'White is positive. Bar height is a visual scale, not a win probability.': 'Pozitif değerler beyazın üstünlüğünü gösterir. Çubuğun yüksekliği kazanma olasılığını belirtmez.',
    'Show arrows and labels on the board': 'Tahtada okları ve etiketleri göster',
    'Use blue, orange and purple ranks': 'Mavi, turuncu ve mor renkleri kullan',
    'Candidate moves': 'Aday hamle sayısı',
    'Arrow width': 'Ok kalınlığı',
    'Arrow opacity': 'Ok opaklığı',
    'Label size': 'Etiket boyutu',
    'Ranks compare moves for the side to move. Third place can still be good.': 'Sıralama, oynayacak tarafın hamlelerini karşılaştırır. Üçüncü seçenek de iyi olabilir.',
    'Bundled': 'Yerleşik',
    'Time limit': 'Süre sınırı',
    'Time only': 'Yalnızca süre',
    'Depth limit': 'Derinlik sınırı',
    'Engine threads': 'İş parçacığı sayısı',
    'Hash memory': 'Önbellek',
    'Search stops at the first limit. Only run trusted programs. A custom engine is used for this session only.': 'İlk sınıra ulaşıldığında arama durur. Yalnızca güvenilir programları çalıştır. Seçtiğin motor sadece bu oturumda kullanılır.',
    'Select a trusted Stockfish executable': 'Güvenilir bir Stockfish programı seç',
    'Select a trusted Windows executable (.exe).': 'Güvenilir bir Windows programı (.exe) seç.',
    'Windows executables (*.exe)': 'Windows programları (*.exe)',
    'Bundled engine verification failed. Reinstall from a verified package.': 'Yerleşik motor doğrulanamadı. Doğrulanmış bir paketten yeniden yükle.',
    'Studies and images (*.sfo *.pgn *.fen *.txt *.png *.jpg *.jpeg *.bmp *.webp *.gif)': 'Çalışmalar ve görüntüler (*.sfo *.pgn *.fen *.txt *.png *.jpg *.jpeg *.bmp *.webp *.gif)',
    'Game histories (*.txt)': 'Oyun geçmişleri (*.txt)',
    'Saved study (*.sfo)': 'Kayıtlı çalışma (*.sfo)',
    'Portable game notation (*.pgn)': 'Taşınabilir oyun gösterimi (*.pgn)',
    'Current position (*.fen)': 'Geçerli konum (*.fen)',
    'Choose a new filename or select the existing file explicitly.': 'Yeni bir dosya adı belirle veya var olan dosyayı doğrudan seç.',
    'Could not open the file: {}': 'Dosya açılamadı: {}',
    'Could not save the file: {}': 'Dosya kaydedilemedi: {}',
    'Choose a FEN, PGN, history or saved study file.': 'FEN, PGN, geçmiş veya kayıtlı çalışma dosyası seç.',
    'Choose a UTF-8 text file.': 'UTF-8 kodlamalı bir metin dosyası seç.',
    'Choose a regular file without links.': 'Bağlantı içermeyen normal bir dosya seç.',
    'File unavailable or too large.': 'Dosyaya erişilemiyor veya dosya çok büyük.',
    'Save with a .sfo, .pgn or .fen extension.': '.sfo, .pgn veya .fen uzantısıyla kaydet.',
    'Study file is too large.': 'Çalışma dosyası çok büyük.',
    'The saved study could not be verified.': 'Kaydedilecek çalışma doğrulanamadı.',
    'Invalid PGN annotation.': 'PGN işareti geçersiz.',
    'Invalid PGN move.': 'PGN hamlesi geçersiz.',
    'Duplicate or oversized PGN tag.': 'Yinelenen veya çok uzun PGN etiketi.',
    'Game exceeds the supported move limit.': 'Oyun desteklenen hamle sınırını aşıyor.',
    'Inconsistent PGN starting position.': 'PGN başlangıç konumu tutarsız.',
    'Invalid game collection.': 'Oyun koleksiyonu geçersiz.',
    'Invalid game selection.': 'Oyun seçimi geçersiz.',
    'Invalid history section.': 'Geçmiş bölümü geçersiz.',
    'Invalid move selection.': 'Hamle seçimi geçersiz.',
    'Invalid or oversized PGN comment.': 'PGN yorumu geçersiz veya çok uzun.',
    'Invalid saved study.': 'Kayıtlı çalışma geçersiz.',
    'Invalid settings.': 'Ayarlar geçersiz.',
    'Invalid standard algebraic notation.': 'Standart cebirsel gösterim geçersiz.',
    'Invalid study text.': 'Çalışma metni geçersiz.',
    'Invalid variation selection.': 'Varyant seçimi geçersiz.',
    'Malformed PGN token.': 'PGN metninde hatalı ifade.',
    'Missing move before a PGN annotation or variation.': 'PGN açıklaması veya varyantından önce hamle eksik.',
    'Missing result between PGN games.': 'PGN oyunları arasında sonuç eksik.',
    'No complete game found.': 'Tam bir oyun bulunamadı.',
    'Only standard chess is supported.': 'Yalnızca standart satranç desteklenir.',
    'PGN move number or turn does not match the position.': 'PGN hamle numarası veya sırası konumla uyuşmuyor.',
    'PGN result contradicts the recorded game.': 'PGN sonucu kayıtlı oyunla çelişiyor.',
    'Too many games.': 'Çok fazla oyun var.',
    'Too many nested PGN variations.': 'Çok fazla iç içe PGN varyantı var.',
    'Unfinished PGN move or variation.': 'PGN hamlesi veya varyantı tamamlanmamış.',
    'Unmatched PGN variation.': 'PGN varyantında eşleşmeyen parantez.',
    'Authorized practice display': 'İzinli antrenman ekranı',
    'Choose a display only for offline or explicitly permitted practice.': 'Yalnızca çevrimdışı veya açıkça izin verilen antrenman için bir ekran seç.',
    'Display disconnected. Choose a source again.': 'Ekran bağlantısı kesildi. Yeniden kaynak seç.',
    'Ready': 'Hazır',
    'Detect orientation automatically': 'Tahta yönünü otomatik belirle',
    'Orientation uncertain. Choose the bottom side.': 'Tahta yönü belirsiz. Alttaki rengi seç.',
    'Manual confirmation required': 'Elle doğrulama gerekiyor',
    'Position unavailable': 'Konum kullanılamıyor',
    'Recognition uncertain': 'Tanıma belirsiz',
    'Recovering board…': 'Tahta yeniden bulunuyor…',
    'Invalid board geometry.': 'Tahta boyutları geçersiz.',
    'Image unavailable or too large.': 'Görüntü kullanılamıyor veya çok büyük.',
    'Choose a supported still image.': 'Desteklenen bir sabit görüntü seç.',
    'Could not decode image.': 'Görüntü okunamadı.',
    'Choose an opaque image without transparency.': 'Saydam olmayan bir görüntü seç.',
    'Use this source’s last-move highlights for turn and en passant': 'Sıra ve geçerken alma için bu kaynaktaki son hamle işaretlerini kullan',
    'Enable only for reliable last-move marks. Drawings or stale highlights can suggest the wrong turn.': 'Yalnızca güvenilir son hamle işaretleri için etkinleştir. Çizimler veya eski işaretler yanlış tarafa işaret edebilir.',
    'No board found. Crop the image to a single board.': 'Tahta bulunamadı. Görüntüyü tek tahta kalacak şekilde kırp.',
    'Multiple possible boards. Select one board.': 'Birden fazla olası tahta var. Tek bir tahta seç.',
    'Position changed or obscured. Clear the board or confirm a new position.': 'Konum değişti veya tahta kapandı. Tahtayı görünür hale getir veya yeni konumu doğrula.',
    'Confirm the side to move or wait for a legal move.': 'Hamle sırasını doğrula veya geçerli bir hamle bekle.',
    'Retry engine': 'Motoru yeniden dene',
    'Analysis paused.': 'Analiz duraklatıldı.',
    'Validating board…': 'Tahta doğrulanıyor…',
    'Engine response timed out.': 'Motor yanıtı zaman aşımına uğradı.',
    'Engine shutdown error: {}': 'Motor kapatılırken hata oluştu: {}',
    'Invalid search limits.': 'Geçersiz arama sınırları.',
    'Unsupported engine setting: {}': 'Desteklenmeyen motor ayarı: {}',
    'Enter a complete six-field FEN.': 'Altı alanın tamamını içeren bir FEN gir.',
    'Analysis settings changed. Analyze again.': 'Analiz ayarları değişti. Yeniden analiz et.',
    'Full strength': 'Tam güç',
    '3500 Elo (full strength if unsupported)': '3500 Elo (desteklenmezse tam güç)',
    'This engine supports {}–{} Elo.': 'Bu motor {}–{} Elo aralığını destekliyor.',
    'This engine does not support Elo settings.': 'Bu motor Elo ayarını desteklemiyor.',
    'Full strength (engine Elo limit {})': 'Tam güç (motorun Elo üst sınırı {})',
    'Full strength (engine does not support {} Elo)': 'Tam güç (motor {} Elo ayarını desteklemiyor)',
    'The game is over. There are no moves to suggest.': 'Oyun bu konumda bitmiş; önerilecek hamle yok.',
    'Stockfish did not return a legal move.': 'Stockfish geçerli bir hamle döndürmedi.',
    'No evaluation': 'Değerlendirme yok',
    'Mate {}': 'Mat {}',
    'Unexpected error: {}': 'Beklenmeyen hata: {}',
    'Drag from the top-left to the bottom-right of the board  |  Esc to cancel': 'Tahtanın sol üstünden sağ altına sürükle  |  ESC: iptal',
    'Stockfish Overlay — Training / Analysis': 'Stockfish Overlay — Eğitim / Analiz',
    'Transparent arrows for personal analysis and permitted practice': 'Kişisel analiz / izinli antrenman için şeffaf ok prototipi',
    r'Example: C:\Stockfish\stockfish-windows-x64.exe': r'Örnek: C:\Stockfish\stockfish-windows-x64.exe',
    'Browse…': 'Gözat…',
    'Stockfish executable:': 'Stockfish .exe dosyası:',
    'Position to analyze (FEN):': 'Analiz edilecek pozisyon (FEN):',
    ' seconds': ' saniye',
    'Human-like moves': 'İnsana benzer hamleler',
    'Favor development, castling and recaptures when evaluations are close.': 'Yakın değerlendirmeli hamlelerde doğal gelişimi, roku ve geri almayı tercih eder.',
    'Black at the bottom (flip board)': 'Siyah taşlar altta (tahtayı çevir)',
    'Analysis time:': 'Analiz süresi:',
    'Engine strength:': 'Motor gücü:',
    'Orientation:': 'Yön:',
    '1. Select the board on screen': '1. Ekranda tahtayı seç',
    '2. Analyze with Stockfish and show the arrow': '2. Stockfish ile analiz et → oku göster',
    'Hide / show arrow': 'Oku gizle / göster',
    'e.g. e2e4 (apply a move manually)': 'Örn. e2e4 (hamleyi elle uygula)',
    'Apply move': 'Hamleyi uygula',
    'Optional: enter a UCI move to advance the position': 'İsteğe bağlı: konumu ilerletmek için UCI hamlesi gir',
    'Select the board and the Stockfish executable, then analyze.': 'Tahtayı seç, Stockfish yolunu göster ve analiz et.',
    'In manual mode, enter the FEN and select the board on your primary monitor.': 'Elle analiz için FEN gir ve birincil monitördeki tahtayı seç.',
    'Position changed. Analyze again for the current position.': 'Konum değişti. Güncel konum için yeniden analiz et.',
    'Stockfish executable': 'Stockfish çalıştırılabilir dosyası',
    'Windows applications (*.exe);;All files (*)': 'Windows uygulaması (*.exe);;Tüm dosyalar (*)',
    'Board selection canceled.': 'Tahta seçimi iptal edildi.',
    'Board selected: {} × {} px. Ready to analyze.': 'Tahta seçildi: {} × {} px. Şimdi analiz et.',
    'Select the board and analyze a move first.': 'Önce tahta seçip bir hamle analiz et.',
    'The FEN position is invalid.': "FEN'deki pozisyon geçerli değil.",
    'Stockfish not found': 'Stockfish bulunamadı',
    'Select the Stockfish executable first.': 'Önce Stockfish .exe dosyasını seç.',
    'No board selected': 'Tahta seçilmedi',
    'Select the chessboard on screen first.': 'Önce ekrandan satranç tahtasını seç.',
    'FEN error': 'FEN hatası',
    'Stockfish is analyzing…': 'Stockfish analiz ediyor...',
    '{} | Suggested move: {} ({}) | {}': '{} | Önerilen hamle: {} ({}) | {}',
    'Analysis error: {}': 'Analiz hatası: {}',
    'This move is illegal in the current position.': 'Bu konum için yasal bir hamle değil.',
    'Move applied. Analyze again for the current position.': 'Hamle uygulandı. Güncel konum için yeniden analiz et.',
    'Move error': 'Hamle hatası',
    'The engine is shutting down. Try closing again in a few seconds.': 'Motor kapanıyor; birkaç saniye sonra tekrar kapat.',
    'Board detection is finishing. Try closing again in a few seconds.': 'Tahta algılama tamamlanıyor. Birkaç saniye sonra tekrar kapat.',
    'Stockfish Overlay — Automatic Training': 'Stockfish Overlay — Otomatik Antrenman',
    'STOCKFISH / ANALYSIS ASSISTANT': 'STOCKFISH / ANALİZ YARDIMCISI',
    'Focus on the board.': 'Tahtaya odaklan.',
    'Automatic board tracking · Live analysis · Three suggested moves': 'Otomatik tahta takibi · Canlı analiz · Üç hamle önerisi',
    '01  Engine and tracking': '01  Motor ve takip',
    'Choose the Stockfish executable…': 'Stockfish dosyasını seç…',
    'Choose file': 'Dosya seç',
    'Engine strength': 'Motor gücü',
    'Favor development and castling when evaluations are close.': 'Yakın değerlendirmeli hamlelerde doğal gelişim ve rok gibi tercihleri öne çıkarır.',
    'Playing style': 'Oyun tarzı',
    'Black at the bottom': 'Siyah taşlar altta',
    'Show suggestions only on my turn': 'Önerileri yalnızca benim sıramda göster',
    'Analysis time per move': 'Hamle başına analiz süresi',
    ' s': ' sn',
    'Keep the position you want to analyze visible. Tracking starts there.': 'Analiz etmek istediğin konumu ekranda açık tut. Takip bu konumdan başlar.',
    'Start automatic tracking': 'Otomatik takibi başlat',
    'Stop': 'Durdur',
    '02  Live status': '02  Canlı durum',
    'Selected move': 'Seçilen hamle',
    'Second and third choices': '2. ve 3. alternatif',
    'Ready. Open a board and start automatic tracking.': 'Hazır. Tahtayı açıp otomatik takibi başlat.',
    'Arrows disappear when the board is hidden. If the image is unclear, tracking keeps the last confirmed position and retries.': 'Tahta görünmezse oklar gizlenir. Belirsiz görüntülerde son doğrulanmış konum korunur ve okuma yeniden denenir.',
    'Correct or reread the position': 'Konumu düzelt veya yeniden oku',
    'Detect automatically': 'Otomatik algıla',
    'White to move': 'Beyaz oynayacak',
    'Black to move': 'Siyah oynayacak',
    'Auto / KQkq / -': 'Otomatik / KQkq / -',
    'Side to move': 'Hamle sırası',
    'Remaining castling rights': 'Kalan rok hakları',
    'Read again and resume': 'Yeniden oku ve devam et',
    'If the turn is unclear, select the side to move and read again. Enter castling rights if you know them.': 'Sıra belirsizse oynayacak rengi seçip yeniden okut. Maç ortasında rok hakkı görünmez; biliyorsan buraya gir.',
    'Choose a piece theme image…': 'Taş teması için örnek resim seç…',
    'If pieces are not recognized, choose a separate image of this theme in the starting position. Your game can stay open.': 'Taşlar tanınmazsa aynı temanın başlangıç dizilişini gösteren ayrı bir resim seç. Açık oyun olduğu yerde kalabilir.',
    'White': 'Beyaz', 'Black': 'Siyah',
    ' (assumed). Correct the turn below if needed.': ' (varsayım). Gerekirse aşağıdan hamle sırasını düzelt.',
    'Side to move: {}{}': 'Sıradaki taraf: {}{}',
    '{} · Midgame image. Verify castling and en passant. Earlier moves and clocks are unknown.': '{} · Oyun ortası görüntüsü. Rok ve geçerken alma haklarını doğrula. Önceki hamleler ve sayaçlar bilinmiyor.',
    'Game history': 'Maç geçmişi',
    'Open history folder': 'Kayıt klasörünü aç',
    'Could not open the history folder.': 'Kayıt klasörü açılamadı.',
    'Could not save game history: {}': 'Maç geçmişi kaydedilemedi: {}',
    'Discard the unsaved moves?': 'Kaydedilemeyen hamleler silinsin mi?',
    'No confirmed moves yet.': 'Henüz doğrulanan hamle yok.',
    'Position read. Tracking continues.': 'Ekrandaki konum okundu. Takip sürüyor.',
    'The selected settings will be used when the board is found.': 'Tahta bulunduğunda seçtiğin ayarlarla okunacak.',
    'Waiting for the board to become visible.': 'Tahtanın görünür olması bekleniyor.',
    'Waiting to read again: {}': 'Yeniden okuma bekleniyor: {}',
    'Select the Stockfish executable': 'Stockfish .exe dosyasını seç',
    'Executables (*.exe);;All files (*)': 'Exe (*.exe);;Tüm dosyalar (*)',
    'Piece theme reference image': 'Taş teması için örnek resim',
    'Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif)': 'Resimler (*.png *.jpg *.jpeg *.bmp *.webp *.gif)',
    'Piece theme saved. Ready to read this theme on screen.': 'Taş teması kaydedildi. Ekrandaki konum bu temayla okunabilir.',
    'Reading the new board orientation.': 'Konum yeni tahta yönüyle okunuyor.',
    'Could not capture the screen.': 'Ekran görüntüsü alınamadı.',
    'Searching for the board.': 'Tahta aranıyor.',
    'Board detection error: {}': 'Tahta arama hatası: {}',
    'Board hidden. Waiting for it to reappear.': 'Tahta görünmüyor; ekranda yeniden belirmesi bekleniyor.',
    'Board found at its new location. Tracking continues.': 'Tahtanın yeni konumu bulundu. Oyun takibi devam ediyor.',
    'Reading position: {} If the piece theme differs, choose a reference image below.': 'Konum okunuyor: {} Taş teması farklıysa aşağıdan örnek resim seçebilirsin.',
    'Searching the screen for a board.': 'Ekrandaki tahta aranıyor.',
    'The board moved or closed. Searching again.': 'Tahta yer değiştirdi veya kapandı; otomatik aranıyor.',
    'Move detected: {}. Preparing the top three suggestions.': 'Otomatik hamle: {}. İlk üç öneri hazırlanıyor.',
    'Image error: {}': 'Görüntü hatası: {}',
    'Game over.': 'Oyun sona erdi.',
    'Engine error: {}': 'Motor hatası: {}',
    'Piece theme not recognized.': 'Taş teması tanınamadı.',
    'The reference pieces do not match the selected orientation and starting position.': 'Örnek görüntüdeki taşlar seçilen yön ve başlangıç dizilişiyle eşleşmedi.',
    'The screenshot must be RGB.': 'Ekran görüntüsü RGB olmalı.',
    'The board image must be square and at least 160 pixels wide.': 'Tahta görüntüsü kare olmalı ve en az 160 piksel olmalı.',
    '{}: unclear piece or marker.': '{}: taş veya işaret net okunamadı.',
    '{}: unclear piece color. Retrying.': '{}: taş rengi belirsiz; yeniden deneniyor.',
    '{}: piece not recognized. Read the board again.': '{}: taş net tanınamadı; yeniden okut.',
    'Invalid position. Check board orientation and piece theme.': 'Tanınan konum geçerli değil. Tahta yönünü ve taş temasını kontrol et.',
    'Castling rights must use KQkq or -.': 'Rok hakları KQkq veya - olmalı.',
    'Invalid position. Check the side to move and the image.': 'Tanınan konum geçerli değil. Hamle sırasını ve görüntüyü kontrol et.',
    'Position mismatch. Check for animation or recognition errors.': 'Pozisyon eşleşmedi; animasyon ya da algılama hatası. Tahtayı kontrol et.',
    'Image unclear. Waiting for the pieces to settle.': 'Görüntü belirsiz; taşların netleşmesi bekleniyor.',
    'Moves detected: {}.': '{} hamle algılandı.',
    'Could not open reference image: {}': 'Referans resmi açılamadı: {}',
    'No board found in reference image. Crop it to the 8 × 8 board.': 'Referans resminde tahta bulunamadı. Resmi 8×8 tahtaya kırp.',
    'Could not save piece theme: {}': 'Taş teması kaydedilemedi: {}',
}


def message_value(value):
    # Keep the localizable reason without retaining exception tracebacks or screen buffers.
    if isinstance(value, Exception):
        if len(value.args) == 1 and isinstance(value.args[0], Message):
            return value.args[0]
        return str(value)
    return value


class Message(str):
    """An English string that retains its format arguments for later translation."""

    def __new__(cls, template, *values):
        values = tuple(message_value(value) for value in values)
        obj = super().__new__(cls, template.format(*values))
        obj.template = template
        obj.values = values
        return obj


def translate(value, language):
    value = message_value(value)
    if isinstance(value, Message):
        template = TURKISH.get(value.template, value.template) if language == 'tr' else value.template
        return template.format(*(translate(v, language) for v in value.values))
    text = str(value)
    return TURKISH.get(text, text) if language == 'tr' else text


class InterfaceLanguage:
    """Refresh display properties in place, including the last status message."""

    def __init__(self, settings=None, *, initial='en'):
        self.settings = settings
        code = settings.value('language') if settings is not None else initial
        self.code = 'tr' if code == 'tr' else 'en'
        self.bindings = {}
        self.toggle_button = QPushButton()
        self.toggle_button.clicked.connect(self.toggle)
        self.update_button()

    def text(self, value):
        return translate(value, self.code)

    def bind(self, setter, value):
        value = message_value(value)
        self.bindings[setter] = value
        setter(self.text(value))

    def widget(self, widget_type, text):
        widget = widget_type()
        self.bind(widget.setText, text)
        return widget

    def combo_item(self, combo, text, data):
        index = combo.count()
        combo.addItem('', data)
        self.bind(partial(combo.setItemText, index), text)

    def update_button(self):
        self.toggle_button.setText('EN' if self.code == 'tr' else 'TR')
        target = 'Switch to English' if self.code == 'tr' else 'Türkçeye geç'
        self.toggle_button.setToolTip(target)
        self.toggle_button.setAccessibleName(target)

    def toggle(self):
        self.code = 'tr' if self.code == 'en' else 'en'
        if self.settings is not None:
            self.settings.setValue('language', self.code)
        for setter, value in self.bindings.items():
            setter(self.text(value))
        self.update_button()
