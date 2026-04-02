# Nebula TV Kodi Plugin - API Endpoint Updates

## Summary of Changes

Fixed the distinction between Nebula channels and categories:

### Endpoints Updated

1. **get_channels()** - Now uses the correct `/video_channels/` endpoint
   - Returns actual Nebula creators/channels
   - URL: `https://content.api.nebula.app/video_channels/`
   - Parameters: `ordering=-published_at`, `page_size=100`
   - Returns: List of channel objects with title, id, etc.

2. **get_categories()** - Uses `/categories/` endpoint (formerly called "get_channels")
   - Returns content categories like Animation, Arts, Coding, Comedy, etc.
   - URL: `https://content.api.nebula.app/categories/`
   - Parameters: `page_size=100`, `type=video_channel`
   - Returns: List of category objects

3. **get_videos()** - Enhanced to support both channel and category filtering
   - URL: `https://content.api.nebula.app/video_episodes/`
   - Parameters:
     - `ordering=-published_at`
     - `page_size=24`
     - `channel={channel_id}` (optional)
     - `category={category}` (optional)
   - Returns: Paginated list of video episodes

### Testing

All endpoints have been verified to work:

```bash
# Test channels (actual Nebula creators)
python test.py --test channels --username user@email.com --password password
# Returns 100 channels like "Tom Scott: England", "RobWords", etc.

# Test categories (content categories)
python test.py --test categories --username user@email.com --password password
# Returns categories like Animation, Arts, Coding, Comedy, Creator Tools, etc.

# Test video filtering by category
python test.py --test videos --category animation --username user@email.com --password password
# Returns 24 animation videos

# Test full playback with category filtering
python test.py --test play --category animation --username user@email.com --password password
# Successfully retrieves manifest and stream URL
```

### Files Updated

- **test.py**: Updated with `get_categories()`, enhanced `get_channels()` and `get_videos()`
- **default.py**: Same updates for the Kodi addon

### Backward Compatibility

The UI structure remains the same - users can browse either by channels or by categories depending on the implementation in the main menu.
