"""
YouTube refresh token almak için bir kere çalıştır (yeni OAuth client
oluşturduğunda ya da mevcut refresh_token "unauthorized_client" hatası
verdiğinde - refresh token'lar belirli bir client_id'ye bağlıdır).

Google'ın eski "urn:ietf:wg:oauth:2.0:oob" (manuel kod yapıştırma) akışı
kaldırıldı - bunun yerine run_local_server() kullanılıyor: taraycıda bir
sekme açılır, izin verdikten sonra Google seni otomatik olarak
http://localhost:<port> adresine yönlendirir ve akış kendiliğinden biter,
kod kopyalamana gerek kalmaz.

Önce yerelde kur: pip install google-auth-oauthlib python-dotenv

Çalıştır: python config/get_youtube_token.py
Çıkan refresh_token'ı .env dosyasına YOUTUBE_REFRESH_TOKEN olarak yaz.

Sorun giderme: "redirect_uri_mismatch" hatası alırsan, Google Cloud
Console'da bu OAuth client'ın tipi "Web application" ise
"Authorized redirect URIs" listesine http://localhost:8765/ eklemen (ve
aşağıdaki port=0 satırını port=8765 yapman) gerekir. Client tipi
"Desktop app" ise bu adım gerekmez - localhost yönlendirmesini otomatik
kabul eder (bu yüzden yeni client oluşturuyorsan "Desktop app" seçmek
daha az sürtünme yaratır).
"""

import os

from dotenv import load_dotenv
from google_auth_oauthlib.flow import InstalledAppFlow

load_dotenv()

# 'youtube' (tam yönetim) branding işlemleri için şart (channelBanners.insert,
# watermarks.set, channels.update) - sadece youtube.upload bunları kapsamaz.
SCOPES = [
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
]

flow = InstalledAppFlow.from_client_config(
    {
        "installed": {
            "client_id": os.getenv("YOUTUBE_CLIENT_ID"),
            "client_secret": os.getenv("YOUTUBE_CLIENT_SECRET"),
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    },
    scopes=SCOPES,
)

# access_type="offline" + prompt="consent" -> Google her zaman bir
# refresh_token döner (daha önce bu client için izin verilmiş olsa bile).
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

print("\nRefresh token (bunu .env'e YOUTUBE_REFRESH_TOKEN olarak yaz):")
print(creds.refresh_token)
