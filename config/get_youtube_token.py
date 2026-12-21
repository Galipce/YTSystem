"""
YouTube refresh token almak için - YENİ bir kanalın ilk token'ı için (spec 0007).
Mevcut bir kanalın kopan bağlantısını yenilemek için bunu değil, dashboard'daki
/youtube-connections sayfasını kullan (spec 0026): kanal kurulum script'i
kayıtlı bir token'ı artık hiç ezmez, yani .env'e yazılan yeni token mevcut bir
kanala ulaşmaz. Refresh token'lar belirli bir client_id'ye bağlıdır.

Kendi bilgisayarında, Docker ile (spec 0007) - repo kökünde, PowerShell'de:

  docker run --rm -it -p 8765:8765 -v "${PWD}/config:/tool:ro" python:3.12-slim sh -c "pip install -q google-auth-oauthlib==1.2.* && python /tool/get_youtube_token.py"

Git Bash'te aynısı, başına MSYS_NO_PATHCONV=1 ve -v "$(pwd -W)/config:/tool:ro" ile.

Client ID ve secret'ı sorar (secret yazılırken görünmez), bir adres basar:
adresi tarayıcıda aç, kanalın hesabıyla izin ver. "Google bu uygulamayı
doğrulamadı" uyarısında Gelişmiş -> devam et (onay ekranı "In production",
doğrulanmamış, kişisel kullanım - BR-5). Google seni
http://localhost:8765 adresine döndürür ve refresh token SADECE senin
ekranına basılır.

Çıkan üç değeri sunucudaki ~/ytsystem/.env dosyasına kanalın kendi
anahtarlarıyla yaz, sonra kurulum script'ini çalıştır:
  <SLUG>_YOUTUBE_CLIENT_ID, <SLUG>_YOUTUBE_CLIENT_SECRET, <SLUG>_YOUTUBE_REFRESH_TOKEN
  (örn. MIND_PATTERNS_YOUTUBE_CLIENT_ID)

Client tipi "Desktop app" olmalı - localhost yönlendirmesini her portta
kabul eder. "Web application" ise "Authorized redirect URIs" listesine
http://localhost:8765/ eklemen gerekir.
"""

import getpass
import os

from google_auth_oauthlib.flow import InstalledAppFlow

PORT = 8765

# 'youtube' (tam yönetim) branding işlemleri için şart (channelBanners.insert,
# watermarks.set, channels.update) - sadece youtube.upload bunları kapsamaz.
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

client_id = os.getenv("YOUTUBE_CLIENT_ID") or input("OAuth client ID: ").strip()
client_secret = os.getenv("YOUTUBE_CLIENT_SECRET") or getpass.getpass("OAuth client secret (görünmez): ").strip()

flow = InstalledAppFlow.from_client_config(
    {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    },
    scopes=SCOPES,
)

# access_type="offline" + prompt="consent" -> Google her zaman bir
# refresh_token döner (daha önce bu client için izin verilmiş olsa bile).
# Container içinde: 0.0.0.0'a bağlan (Docker'ın -p 8765:8765'i ulaşsın),
# tarayıcı açmaya çalışma, adresi bas.
creds = flow.run_local_server(
    host="localhost",
    bind_addr="0.0.0.0",
    port=PORT,
    open_browser=False,
    access_type="offline",
    prompt="consent",
    authorization_prompt_message="Bu adresi tarayıcıda aç:\n{url}\n",
)

print("\nRefresh token (sunucudaki .env'e <SLUG>_YOUTUBE_REFRESH_TOKEN olarak yaz):")
print(creds.refresh_token)
