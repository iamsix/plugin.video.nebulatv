import sys
import urllib.parse as urlparse
import xbmc
import xbmcgui
import xbmcplugin
import xbmcaddon
import requests
import json
import m3u8
import datetime
import base64

addon = xbmcaddon.Addon()
addon_id = addon.getAddonInfo('id')
addon_name = addon.getAddonInfo('name')

HEADERS = {
    'User-Agent': 'Unofficial sixis Kodi extension for Nebula',
    'Accept': 'application/json',
    'Content-Type': 'application/json'
}

NEBULA_API_BASE = 'https://content.api.nebula.app'
USERS_API_BASE = 'https://api.watchnebula.com/api/v1'
AUTH_API_BASE = 'https://users.api.nebula.app/api/v1'
STARLIGHT_BASE = 'https://starlight.nebula.tv/v1'

def get_url(mode, **kwargs):
    """Helper to build a plugin URL with properly encoded parameters."""
    kwargs['mode'] = mode
    return sys.argv[0] + '?' + urlparse.urlencode(kwargs)

def add_dir(name, url, mode, icon='', fanart='', is_folder=True):
    li = xbmcgui.ListItem(name)
    li.setArt({'icon': icon, 'fanart': fanart})
    xbmcplugin.addDirectoryItem(handle=int(sys.argv[1]), url=url, listitem=li, isFolder=is_folder)

def login():
    """Perform login and store authentication tokens."""
    # Prompt for Email
    email_input = xbmcgui.Dialog().input('Enter Nebula Email')
    if not email_input:
        return False
    email = email_input.strip()

    # Prompt for Password. We use INPUT_ALPHANUM instead of INPUT_PASSWORD 
    # to avoid Kodi's internal obfuscation/confirmation logic which often 
    # returns the 'hash' instead of cleartext to the script.
    password = xbmcgui.Dialog().input('Enter Nebula Password', type=xbmcgui.INPUT_ALPHANUM)
    if not password:
        return False

    if not email or not password:
        xbmcgui.Dialog().ok(addon_name, 'Email or password cannot be empty.')
        return False

    try:
        xbmc.log(f"NebulaTV: Attempting login for {email}", xbmc.LOGINFO)
        
        # Step 1: Post credentials to get API key for content access
        creds = {'email': email, 'password': password}
        resp = requests.post(f'{USERS_API_BASE}/auth/login/', json=creds, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            xbmc.log(f"NebulaTV: Login failed ({resp.status_code}): {resp.text}", xbmc.LOGERROR)
            xbmcgui.Dialog().ok('Login Failed', 'Invalid email or password.')
            return False

        api_key = resp.json().get('key')
        if not api_key:
            xbmcgui.Dialog().ok('Login Error', 'No API key in response.')
            return False

        # Step 2: Use API key to get JWT token for manifest access
        jwt_headers = HEADERS.copy()
        jwt_headers['Authorization'] = f'Token {api_key}'
        resp = requests.post(f'{AUTH_API_BASE}/authorization/', json={}, headers=jwt_headers, timeout=15)
        if resp.status_code == 200:
            jwt_token = resp.json().get('token')
        else:
            # Fallback: use credentials to get JWT directly
            resp = requests.post(f'{AUTH_API_BASE}/authorization/', json={'email': email, 'password': password}, headers=HEADERS, timeout=15)
            jwt_token = resp.json().get('token') if resp.status_code == 200 else None
            
        if not jwt_token:
            xbmcgui.Dialog().ok('Login Error', 'Could not obtain JWT token.')
            return False

        # Decode JWT to check subscription status
        parts = jwt_token.split('.')
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + '=='))
        user_email = payload.get('user_email', 'User')
        is_subscribed = payload.get('is_subscribed', False)

        # Store credentials and tokens ONLY on successful login
        addon.setSetting('nebula_api_key', api_key)
        addon.setSetting('nebula_jwt_token', jwt_token)
        addon.setSetting('username', email)  # Keep email for UI display if needed
        addon.setSetting('password', '')     # Ensure password is cleared
        subscription_status = 'Yes' if is_subscribed else 'No'
        xbmcgui.Dialog().ok('Success', f'Logged in as {user_email}\nSubscribed: {subscription_status}')
        return True
    except Exception as e:
        xbmcgui.Dialog().ok('Error', f'Login failed: {str(e)}')
        return False

def logout():
    addon.setSetting('nebula_api_key', '')
    addon.setSetting('nebula_jwt_token', '')
    addon.setSetting('username', '')
    addon.setSetting('password', '')
    xbmcgui.Dialog().ok('Logged Out', 'Credentials cleared.')

def get_api_headers():
    headers = HEADERS.copy()
    api_key = addon.getSetting('nebula_api_key')
    if api_key:
        headers['X-API-Key'] = api_key
    return headers

def ensure_valid_token():
    """Check if JWT is valid/present and refresh using API Key if necessary."""
    jwt_token = addon.getSetting('nebula_jwt_token')
    api_key = addon.getSetting('nebula_api_key')
    if not api_key:
        return None

    # Check if existing token is still valid (expiry check)
    if jwt_token:
        try:
            parts = jwt_token.split('.')
            payload = json.loads(base64.urlsafe_b64decode(parts[1] + '=='))
            # If it expires in more than 5 minutes, use it
            if payload.get('exp', 0) > (datetime.datetime.now(datetime.timezone.utc).timestamp() + 300):
                return jwt_token
        except Exception:
            pass

    # Token is missing or expired; refresh using API Key (Token auth)
    try:
        h = HEADERS.copy()
        h['Authorization'] = f'Token {api_key}'
        resp = requests.post(f'{AUTH_API_BASE}/authorization/', json={}, headers=h, timeout=10)
        if resp.status_code == 200:
            new_token = resp.json().get('token')
            addon.setSetting('nebula_jwt_token', new_token)
            return new_token
    except Exception:
        pass
    return None

def get_manifest_headers():
    headers = HEADERS.copy()
    jwt_token = ensure_valid_token()
    if jwt_token:
        headers['Authorization'] = f'Bearer {jwt_token}'
    return headers


def get_channels():
    url = f'{NEBULA_API_BASE}/video_channels/'
    params = {'ordering': '-published_at', 'page_size': 100}
    try:
        resp = requests.get(url, headers=get_api_headers(), params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('results', [])
    except Exception:
        pass
    return []


def get_categories():
    url = f'{NEBULA_API_BASE}/categories/'
    params = {'page_size': 100, 'type': 'video_channel'}
    try:
        resp = requests.get(url, headers=get_api_headers(), params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('results', [])
    except Exception:
        pass
    return []


def get_videos(channel_id=None, category=None, page=1):
    url = f'{NEBULA_API_BASE}/video_episodes/'
    params = {'ordering': '-published_at', 'page_size': 24, 'offset': (page - 1) * 24}
    if channel_id:
        params['channel'] = channel_id
    if category:
        params['category'] = category
    try:
        resp = requests.get(url, headers=get_api_headers(), params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('results', [])
    except Exception:
        pass
    return []


def get_video_data(video_id):
    """Fetch metadata for a single video episode."""
    url = f'{NEBULA_API_BASE}/video_episodes/{video_id}/'
    try:
        resp = requests.get(url, headers=get_api_headers(), timeout=10)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


def get_followed_channels_videos(page=1):
    """Get videos from followed channels using JWT Bearer token."""
    jwt_token = addon.getSetting('nebula_jwt_token')
    if not jwt_token:
        return []
    
    url = f'{NEBULA_API_BASE}/video_episodes/'
    params = {'following': 'true', 'ordering': '-published_at', 'page_size': 24, 'offset': (page - 1) * 24}
    try:
        headers = get_manifest_headers()
        resp = requests.get(url, headers=headers, params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('results', [])
    except Exception:
        pass
    return []


def get_watch_later(page=1):
    """Get videos from watch-later playlist using JWT Bearer token."""
    jwt_token = addon.getSetting('nebula_jwt_token')
    if not jwt_token:
        return []
    
    url = f'{NEBULA_API_BASE}/user_playlists/watch-later/video_episodes/'
    params = {'ordering': '-added_to_playlist', 'page_size': 24, 'offset': (page - 1) * 24}
    try:
        headers = get_manifest_headers()
        resp = requests.get(url, headers=headers, params=params, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('results', [])
    except Exception:
        pass
    return []


def get_video_url(video_id):
    jwt_token = addon.getSetting('nebula_jwt_token')
    if not jwt_token:
        return None, []
    
    try:
        from urllib.parse import urljoin
        import m3u8
        
        # Use parameters verified in test.py to ensure the full manifest is returned
        params = {
            'app_version': '26.4.0',
            'platform': 'web',
            'compatibility': '',
            'all_manifest': 'true'
        }
        url = f'{NEBULA_API_BASE}/video_episodes/{video_id}/manifest.m3u8'
        resp = requests.get(url, headers=get_manifest_headers(), params=params, timeout=15, allow_redirects=True)
        
        if resp.status_code != 200:
            xbmc.log(f"NebulaTV: Manifest request failed with status {resp.status_code}", xbmc.LOGERROR)
            return None, []
        
        master_url = resp.url
        subtitle_urls = []
        
        # Attempt to parse subtitles, but don't fail the whole request if parsing fails
        try:
            playlist = m3u8.loads(resp.text, uri=master_url)
            for sub in playlist.subtitles:
                if sub.uri:
                    s_uri = sub.uri
                    if not s_uri.startswith('http'):
                        s_uri = urljoin(master_url, s_uri)
                    subtitle_urls.append(s_uri)
        except Exception as parse_err:
            xbmc.log(f"NebulaTV: Subtitle parsing failed (non-critical): {parse_err}", xbmc.LOGWARNING)
        
        # We return the Master Manifest because InputStream Adaptive handles
        # resolution switching and HLS subtitles much more reliably.
        return master_url, subtitle_urls
        
    except Exception as e:
        xbmc.log(f"NebulaTV: Error getting play URL: {e}", xbmc.LOGERROR)
        return None, []

class NebulaPlayer(xbmc.Player):
    def __init__(self, video_id, duration):
        super().__init__()
        self.video_id = video_id
        self.duration = float(duration)
        self.last_position = 0
        self.is_active = True

    def _report_progress(self, finished=False):
        """Sends a PATCH request to update the user's progress on Nebula."""
        try:
            total = self.duration
            if total <= 0:
                try: total = self.getTotalTime()
                except: total = self.last_position

            if finished:
                # Mark as 100% watched
                value = int(total)
            else:
                # Use getTime() if possible, otherwise fallback to last known position
                try:
                    curr = self.getTime()
                    self.last_position = curr
                except:
                    curr = self.last_position
                
                # 95% threshold to mark as fully watched
                if total > 0 and (curr / total) > 0.95:
                    value = int(total)
                else:
                    value = int(curr)

            if value > 0:
                url = f'{NEBULA_API_BASE}/video_episodes/{self.video_id}/progress/'
                requests.patch(url, headers=get_manifest_headers(), json={'value': value}, timeout=5)
        except Exception as e:
            xbmc.log(f"NebulaTV: Progress sync failed: {e}", xbmc.LOGDEBUG)

    def onPlayBackPaused(self):
        self._report_progress()

    def onPlayBackStopped(self):
        if self.is_active:
            self._report_progress()
            self.is_active = False

    def onPlayBackEnded(self):
        if self.is_active:
            self._report_progress(finished=True)
            self.is_active = False

def list_videos(videos, mode, page, **url_vars):
    """Helper to render a list of video items to the Kodi UI."""
    handle = int(sys.argv[1])

    # # Client-side sort to ensure strict chronological order if the API fails to provide it.
    # # We exclude 'watch-later' as that uses a specific playlist ordering.
    if mode != 'watch-later':
        videos.sort(key=lambda x: x.get('published_at') or '', reverse=True)

    for vid in videos:
        title = vid.get('title', 'Unknown Video')
        # Try to get channel title from top level or nested channel object
        channel_title = vid.get('channel_title') or vid.get('channel', {}).get('title', 'Nebula')

        # Extract images from the API response
        images = vid.get('images', {})
        thumb_url = images.get('thumbnail', {}).get('src', '')
        icon_url = images.get('channel_avatar', {}).get('src', '')

        display_label = f'{channel_title} - {title}'
        li = xbmcgui.ListItem(display_label)
        li.setArt({
            'thumb': thumb_url,
            'icon': icon_url,
            'fanart': thumb_url
        })
        info_tag = li.getVideoInfoTag()
        info_tag.setMediaType('episode')
        info_tag.setTvShowTitle(channel_title)
        info_tag.setTitle(title)
        
        published_at_str = vid.get('published_at', '')
        li.setDateTime(published_at_str)
        if published_at_str:
            # Nebula provides ISO 8601: 2026-03-26T00:11:52Z
            # Convert to YYYY-MM-DD HH:MM:SS for precise sorting
            full_date = published_at_str.replace('T', ' ').replace('Z', '')
            info_tag.setPremiered(full_date)
            li.setProperty('date', full_date)
            li.setProperty('lastmodified', full_date)

            try:
                year = int(published_at_str.split('-')[0])
                info_tag.setYear(year)
            except (ValueError, IndexError):
                pass
        info_tag.setPlot(vid.get('description', ''))
        li.setProperty('IsPlayable', 'true')
        url = get_url('play', video_id=vid['id'])
        xbmcplugin.addDirectoryItem(handle=handle, url=url, listitem=li, isFolder=False)

    if len(videos) == 24:
        # Add a "Next Page" item if we likely have more results
        params = {k: v for k, v in url_vars.items() if v is not None and v != ''}
        params['page'] = page + 1
        next_url = get_url(mode, **params)
        add_dir('Next Page >>', next_url, mode)

    # Enable sorting by date and name in the Kodi UI
    # xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_DATE)
    # xbmcplugin.addSortMethod(handle, xbmcplugin.SORT_METHOD_LABEL)
    xbmcplugin.endOfDirectory(handle)

def main():
    args = urlparse.parse_qs(sys.argv[2][1:])
    mode = args.get('mode', ['main'])[0]
    handle = int(sys.argv[1])

    if mode == 'main':
        nebula_api_key = addon.getSetting('nebula_api_key')
        if nebula_api_key:
            add_dir('Browse Videos', get_url('categories'), 'categories')
            add_dir('Browse Channels', get_url('channels'), 'channels')
            add_dir('Followed Channels', get_url('followed'), 'followed')
            add_dir('Watch Later', get_url('watch-later'), 'watch-later')
            add_dir('Logout', get_url('logout'), 'logout', is_folder=False)
        else:
            add_dir('Login', get_url('login'), 'login', is_folder=False)
        xbmcplugin.endOfDirectory(handle)

    elif mode == 'login':
        if login():
            xbmc.executebuiltin('Container.Refresh')

    elif mode == 'logout':
        logout()
        xbmc.executebuiltin('Container.Refresh')

    elif mode == 'channels':
        for ch in get_channels():
            add_dir(ch['title'], get_url('channel', channel_id=ch['id']), 'channel')
        xbmcplugin.endOfDirectory(handle)

    elif mode == 'categories':
        add_dir('Everything', get_url('videos_list'), 'videos_list')
        for cat in get_categories():
            add_dir(cat['title'], get_url('videos_list', category=cat['slug']), 'videos_list')
        xbmcplugin.endOfDirectory(handle)

    elif mode == 'videos_list':
        cat = args.get('category', [None])[0]
        page = int(args.get('page', ['1'])[0])
        list_videos(get_videos(category=cat, page=page), 'videos_list', page, category=cat)

    elif mode == 'channel':
        channel_id = args.get('channel_id', [''])[0]
        page = int(args.get('page', ['1'])[0])
        list_videos(get_videos(channel_id=channel_id, page=page), 'channel', page, channel_id=channel_id)

    elif mode == 'followed':
        page = int(args.get('page', ['1'])[0])
        list_videos(get_followed_channels_videos(page=page), 'followed', page)

    elif mode == 'watch-later':
        page = int(args.get('page', ['1'])[0])
        list_videos(get_watch_later(page=page), 'watch-later', page)

    elif mode == 'play':
        video_id = args.get('video_id', [''])[0]
        
        # Fetch fresh metadata to keep URLs clean and support external triggers
        vid = get_video_data(video_id)
        if not vid:
            xbmcgui.Dialog().ok('Error', 'Failed to fetch video metadata')
            return

        title = vid.get('title', 'Video')
        channel = vid.get('channel_title') or vid.get('channel', {}).get('title', 'Nebula')
        duration = vid.get('duration', 0)
        plot = vid.get('description', addon_name)

        video_url, subtitle_urls = get_video_url(video_id)
        if video_url:
            li = xbmcgui.ListItem(title)
            li.setPath(video_url)
            li.setProperty('IsPlayable', 'true')

            # Populate metadata for the player (fixes remote/JSON-RPC starts)
            info_tag = li.getVideoInfoTag()
            info_tag.setMediaType('episode')
            info_tag.setTitle(title)
            info_tag.setTvShowTitle(channel)
            info_tag.setDuration(int(float(duration)))
            info_tag.setPlot(plot)
            
            published_at = vid.get('published_at')
            if published_at:
                date_only = published_at.split('T')[0]
                info_tag.setPremiered(date_only)
                li.setProperty('lastmodified', published_at.replace('T', ' ').replace('Z', ''))
            
            # Setup InputStream Adaptive for robust HLS support (subtitles + auth)
            if '.m3u8' in video_url:
                li.setProperty('inputstream', 'inputstream.adaptive')
                li.setProperty('inputstream.adaptive.manifest_type', 'hls')
                
                # Apply resolution capping via InputStream Adaptive properties
                max_res = addon.getSetting('max_resolution') or 'Unlimited'
                if max_res != 'Unlimited':
                    res_map = {'480p': 480, '720p': 720, '1080p': 1080, '2160p': 2160}
                    max_h = res_map.get(max_res, 2160)
                    li.setProperty('inputstream.adaptive.max_video_resolution_height', str(max_h))
                
                # Pass Authorization headers so segments can be fetched by the player
                jwt_token = addon.getSetting('nebula_jwt_token')
                if jwt_token:
                    # URL encode the User-Agent to ensure spaces don't break the property string
                    ua = urlparse.quote(HEADERS['User-Agent'])
                    header_str = f'Authorization=Bearer {jwt_token}&User-Agent={ua}'
                    li.setProperty('inputstream.adaptive.manifest_headers', header_str)
                    li.setProperty('inputstream.adaptive.stream_headers', header_str)

            if subtitle_urls:
                li.setSubtitles(subtitle_urls)
                # Attempt to set the first subtitle as default
                li.setProperty('subtitle', subtitle_urls[0])
            xbmcplugin.setResolvedUrl(handle, True, li)

            # Keep script alive to monitor playback events for progress reporting
            player = NebulaPlayer(video_id, duration)
            monitor = xbmc.Monitor()
            # Wait for playback to start or terminal state
            for _ in range(20):
                if player.isPlaying() or monitor.abortRequested() or not player.is_active:
                    break
                xbmc.sleep(500)
            # Monitor until playback is no longer active (Stopped/Ended) or Kodi exits
            while player.is_active and not monitor.abortRequested():
                if player.isPlaying():
                    try: player.last_position = player.getTime()
                    except: pass
                if monitor.waitForAbort(1):
                    break
        else:
            xbmcgui.Dialog().ok('Error', 'Failed to get video URL')
    else:
        xbmcgui.Dialog().ok(addon_name, 'Unknown mode: ' + mode)

if __name__ == '__main__':
    main()