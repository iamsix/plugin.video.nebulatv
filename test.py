#!/usr/bin/env python3
"""Standalone Nebula.tv endpoint tester (no Kodi required)."""

import argparse
import os
import sys
import json
import requests
import m3u8
from pathlib import Path

NEBULA_API_BASE = 'https://content.api.nebula.app'
USERS_API_BASE = 'https://api.watchnebula.com/api/v1'
STARLIGHT_BASE = 'https://starlight.nebula.tv/v1'
CACHE_FILE = Path.home() / '.nebula_cache.json'
HEADERS = {
    'User-Agent': 'Unofficial sixis Kodi extension for Nebula',
    'Accept': 'application/json',
    'Content-Type': 'application/json'
}


def load_cache():
    """Load cached tokens if available."""
    if CACHE_FILE.exists():
        try:
            with open(CACHE_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return None


def save_cache(auth_data):
    """Save tokens to cache file."""
    try:
        with open(CACHE_FILE, 'w') as f:
            json.dump(auth_data, f)
    except Exception as e:
        print(f'Warning: Could not save cache: {e}')


def login(username, password):
    import json
    
    # Step 1: Post credentials to get auth key
    url = f'{USERS_API_BASE}/auth/login/'
    body = {'email': username, 'password': password}
    print(f'Login request to: {url}')
    r = requests.post(url, json=body, headers=HEADERS, timeout=15)
    
    if r.status_code != 200:
        print(f'Login error: {r.status_code}')
        print(f'Response: {r.text}')
        return None
    
    auth_key = r.json().get('key')
    
    print(f'Got auth key: {auth_key}')
    
    # Step 2: Use auth key to get JWT token for manifest access
    jwt_headers = HEADERS.copy()
    jwt_headers['Authorization'] = f'Token {auth_key}'
    r = requests.post('https://users.api.nebula.app/api/v1/authorization/', json={}, headers=jwt_headers, timeout=15)
    if r.status_code == 200:
        jwt_token = r.json().get('token')
        print(f'Got JWT token for manifest access')
    else:
        # Fallback: use original credentials to get JWT
        r = requests.post('https://users.api.nebula.app/api/v1/authorization/', 
                         json={'email': username, 'password': password},
                         headers=HEADERS, timeout=15)
        jwt_token = r.json().get('token') if r.status_code == 200 else None
        if jwt_token:
            print(f'Got JWT token from credentials fallback')
        else:
            print(f'Warning: Could not get JWT token (status {r.status_code})')
    
    # Get user info to verify subscription (optional)
    try:
        user_headers = HEADERS.copy()
        user_headers['Authorization'] = f'Token {auth_key}'
        r = requests.get(f'{USERS_API_BASE}/auth/user/', headers=user_headers, timeout=15)
        if r.status_code == 200:
            user = r.json()
            print(f'Logged in as: {user.get("email")}')
            print(f'Account type: {user.get("account_type")}')
            print(f'User ID: {user.get("pk")}')
        else:
            print(f'User info not available (status {r.status_code})')
    except Exception as e:
        print(f'Could not get user info: {e}')
    
    auth_data = {'api_key': auth_key, 'jwt_token': jwt_token}
    save_cache(auth_data)
    return auth_data


def get_channels(auth_key):
    url = f'{NEBULA_API_BASE}/video_channels/'
    params = {'ordering': '-published_at', 'page_size': 100}
    headers = HEADERS.copy()
    headers['X-API-Key'] = auth_key
    r = requests.get(url, headers=headers, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    print('channels: count=', len(data.get('results', [])))
    return data


def get_categories(auth_key):
    url = f'{NEBULA_API_BASE}/categories/'
    params = {'page_size': 100, 'type': 'video_channel'}
    headers = HEADERS.copy()
    headers['X-API-Key'] = auth_key
    r = requests.get(url, headers=headers, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    print('categories: count=', len(data.get('results', [])))
    return data


def get_videos(auth_key, channel_id=None, category=None, page=1):
    url = f'{NEBULA_API_BASE}/video_episodes/'
    params = {'ordering': '-published_at', 'page_size': 24, 'page': page}
    if channel_id:
        params['channel'] = channel_id
    if category:
        params['category'] = category
    headers = HEADERS.copy()
    headers['X-API-Key'] = auth_key
    r = requests.get(url, headers=headers, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    print('videos: count=', len(data.get('results', [])), 'page=', page)
    for video in data.get('results', [])[:3]:
        print(f"  - {video.get('title')} (id: {video.get('id')})")
    return data


def get_followed_channels_videos(jwt_token, page=1):
    """Get videos from followed channels."""
    url = f'{NEBULA_API_BASE}/video_episodes/'
    params = {'following': 'true', 'ordering': '-published_at', 'page_size': 24, 'page': page}
    headers = HEADERS.copy()
    headers['Authorization'] = f'Bearer {jwt_token}'
    r = requests.get(url, headers=headers, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    print('followed videos: count=', len(data.get('results', [])), 'page=', page)
    for video in data.get('results', [])[:3]:
        print(f"  - {video.get('title')} (id: {video.get('id')})")
    return data


def get_watch_later(jwt_token, page=1):
    """Get watch later playlist."""
    url = f'{NEBULA_API_BASE}/user_playlists/watch-later/video_episodes/'
    params = {'ordering': '-added_to_playlist', 'page_size': 24, 'page': page}
    headers = HEADERS.copy()
    headers['Authorization'] = f'Bearer {jwt_token}'
    r = requests.get(url, headers=headers, params=params, timeout=15)
    r.raise_for_status()
    data = r.json()
    print('watch later: count=', len(data.get('results', [])), 'page=', page)
    for video in data.get('results', [])[:3]:
        print(f"  - {video.get('title')} (id: {video.get('id')})")
    return data


def get_play_url(jwt_token, video_id):
    # Request manifest from content API with JWT Bearer token
    url = f'{NEBULA_API_BASE}/video_episodes/{video_id}/manifest.m3u8'
    params = {
        'app_version': '26.4.0',
        'platform': 'web',
        'compatibility': '',
        'all_manifest': 'true'
    }
    headers = HEADERS.copy()
    headers['Authorization'] = f'Bearer {jwt_token}'
    
    try:
        # Follow redirect from manifest endpoint to starlight CDN
        print(f'Requesting manifest: {url}')
        r = requests.get(url, headers=headers, params=params, timeout=15, allow_redirects=True)
        print(f'Manifest response status: {r.status_code}')
        
        if r.status_code != 200:
            print(f'Error: {r.status_code}')
            print(f'Response: {r.text[:200]}')
            return None
        
        # Parse the M3U8 manifest to extract starlight URLs
        print('[OK] Got manifest')
        
        # Parse with base_uri set
        manifest_url = r.url  # Use the final URL after redirects
        playlist = m3u8.loads(r.text, uri=manifest_url)
        
        if playlist.playlists:
            # Use the first available quality (highest bitrate by default)
            # Get the URI which might be relative or absolute
            stream_uri = playlist.playlists[0].uri
            
            # If relative, resolve it relative to the manifest URL
            if stream_uri and not stream_uri.startswith('http'):
                from urllib.parse import urljoin
                stream_url = urljoin(manifest_url, stream_uri)
            else:
                stream_url = stream_uri
            
            print(f'[OK] Play URL: {stream_url}')
            return stream_url
        
        print('No streams found in manifest')
        return None
    except Exception as e:
        print(f'Error getting play URL: {e}')
        import traceback
        traceback.print_exc()
        return None


def main():
    parser = argparse.ArgumentParser(description='Nebula.tv API smoke test (no Kodi).')
    parser.add_argument('--username', help='Nebula email username')
    parser.add_argument('--password', help='Nebula password')
    parser.add_argument('--test', choices=['login', 'channels', 'categories', 'videos', 'followed', 'watch-later', 'play'], default='login')
    parser.add_argument('--channel-id', help='Channel ID for video list', default=None)
    parser.add_argument('--category', help='Category for video list', default=None)
    parser.add_argument('--video-id', help='Video ID for playback URL test', default=None)
    args = parser.parse_args()

    # Always try to load from cache first unless we need to login
    auth_data = None
    if args.test != 'login':
        auth_data = load_cache()
        if auth_data:
            print('Using cached authentication tokens')
        else:
            print('No cached tokens found, will need to authenticate')

    # Only require credentials/login if we don't have cached auth OR we're explicitly testing login
    if (args.test == 'login') or (not auth_data):
        username = args.username or os.environ.get('NEBULA_USERNAME')
        password = args.password or os.environ.get('NEBULA_PASSWORD')
        
        if not username or not password:
            print('Username/password are required for auth tests. Provide --username/--password or env NEBULA_USERNAME/NEBULA_PASSWORD')
            sys.exit(1)
        
        auth_data = login(username, password)
        if not auth_data:
            print('Authentication failed')
            sys.exit(1)

    if args.test == 'channels':
        chans = get_channels(auth_data['api_key'])
        print(f'\nGot {len(chans.get("results", []))} channels total')
        return

    if args.test == 'categories':
        cats = get_categories(auth_data['api_key'])
        print(f'\nGot {len(cats.get("results", []))} categories')
        for cat in cats.get('results', [])[:5]:
            print(f'  - {cat.get("title")}')
        return

    if args.test == 'videos':
        videos = get_videos(auth_data['api_key'], channel_id=args.channel_id, category=args.category)
        print(f'\nGot {len(videos.get("results", []))} videos total')
        return

    if args.test == 'followed':
        followed = get_followed_channels_videos(auth_data['jwt_token'])
        print(f'\nGot {len(followed.get("results", []))} followed channel videos')
        return

    if args.test == 'watch-later':
        watch_later = get_watch_later(auth_data['jwt_token'])
        print(f'\nGot {len(watch_later.get("results", []))} watch later videos')
        return

    if args.test == 'play':
        video_id = args.video_id
        if not video_id:
            # Auto-fetch a video if not provided
            videos_response = get_videos(auth_data['api_key'], category=args.category)
            videos = videos_response.get('results', [])
            if videos:
                video_id = videos[0]['id']
                print('Using first video ID:', video_id)
            else:
                print('No videos found. Provide --video-id explicitly')
                sys.exit(1)
        play_url = get_play_url(auth_data['jwt_token'], video_id)
        return

    if args.test == 'login':
        print('login test completed')


if __name__ == '__main__':
    main()
