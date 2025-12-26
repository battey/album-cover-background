#!/usr/bin/env python3
"""
Album Cover Wallpaper Generator
Creates a double-wide 4K wallpaper from four album covers.
"""

import argparse
import requests
from PIL import Image, ImageDraw, ImageFilter
from io import BytesIO
import re
import sys
import subprocess
import platform
import os
import unicodedata


def hex_to_rgb(hex_color):
    """Convert hex color to RGB tuple."""
    hex_color = hex_color.lstrip('#')
    return tuple(int(hex_color[i:i+2], 16) for i in (0, 2, 4))


def normalize_filename(text):
    """
    Normalize text for use in filenames.
    Converts to lowercase, removes special characters, replaces spaces with hyphens.
    """
    # Convert to lowercase
    text = text.lower()
    # Normalize unicode characters (e.g., é -> e)
    text = unicodedata.normalize('NFKD', text)
    # Remove special characters, keep only alphanumeric, spaces, and hyphens
    text = re.sub(r'[^\w\s-]', '', text)
    # Replace spaces and multiple hyphens with single hyphen
    text = re.sub(r'[-\s]+', '-', text)
    # Remove leading/trailing hyphens
    text = text.strip('-')
    return text


def find_album_cover(artist, album):
    """
    Find the highest resolution album cover available.
    Tries multiple sources to get the best quality image.
    """
    print(f"Searching for {artist} - {album}...")
    
    # Try Last.fm API first (no auth required, good quality)
    try:
        url = f"http://ws.audioscrobbler.com/2.0/?method=album.getinfo&api_key=b25b959554ed76058ac220b7b2e0a026&artist={artist}&album={album}&format=json"
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            if 'album' in data and 'image' in data['album']:
                # Last.fm provides images in different sizes, get the largest
                images = data['album']['image']
                # Sort by size (extralarge is usually best)
                size_order = ['extralarge', 'large', 'medium', 'small']
                for size in size_order:
                    for img in images:
                        if img.get('size') == size and img.get('#text'):
                            img_url = img['#text']
                            if img_url:
                                img_data = download_image(img_url)
                                if img_data:
                                    print(f"  ✓ Found via Last.fm ({size})")
                                    return img_data
    except Exception as e:
        pass
    
    # Fallback: Try MusicBrainz cover art
    try:
        # First get MusicBrainz release ID
        mb_url = f"https://musicbrainz.org/ws/2/release/?query=artist:{artist} AND release:{album}&fmt=json&limit=1"
        mb_response = requests.get(mb_url, headers={'User-Agent': 'AlbumCoverWallpaper/1.0'}, timeout=10)
        if mb_response.status_code == 200:
            mb_data = mb_response.json()
            if mb_data.get('releases'):
                release_id = mb_data['releases'][0]['id']
                # Get cover art from coverartarchive.org
                cover_url = f"https://coverartarchive.org/release/{release_id}/front-500"
                img_data = download_image(cover_url)
                if img_data:
                    print(f"  ✓ Found via MusicBrainz")
                    return img_data
    except Exception as e:
        pass
    
    # Final fallback: Try iTunes API
    try:
        itunes_url = f"https://itunes.apple.com/search?term={artist}+{album}&entity=album&limit=1"
        itunes_response = requests.get(itunes_url, timeout=10)
        if itunes_response.status_code == 200:
            itunes_data = itunes_response.json()
            if itunes_data.get('results'):
                # Get the highest resolution available (usually 1000x1000)
                artwork_url = itunes_data['results'][0].get('artworkUrl100', '')
                if artwork_url:
                    # Replace 100x100 with 1000x1000 for higher resolution
                    high_res_url = artwork_url.replace('100x100', '1000x1000')
                    img_data = download_image(high_res_url)
                    if img_data:
                        print(f"  ✓ Found via iTunes")
                        return img_data
    except Exception as e:
        pass
    
    print(f"  ✗ Could not find album cover")
    return None


def download_image(url):
    """Download an image from a URL and return PIL Image object."""
    try:
        response = requests.get(url, timeout=15, headers={'User-Agent': 'Mozilla/5.0'})
        if response.status_code == 200:
            img = Image.open(BytesIO(response.content))
            # Convert to RGB if necessary (handles RGBA, P, etc.)
            if img.mode != 'RGB':
                rgb_img = Image.new('RGB', img.size, (255, 255, 255))
                rgb_img.paste(img, mask=img.split()[3] if img.mode == 'RGBA' else None)
                img = rgb_img
            return img
    except Exception as e:
        pass
    return None


def add_drop_shadow(img, shadow_offset=20, shadow_blur=40, shadow_opacity=200):
    """
    Add a drop shadow to an image.
    Returns a new image with shadow.
    """
    # Convert input to RGBA if needed
    if img.mode != 'RGBA':
        img = img.convert('RGBA')
    
    # Create shadow layer (larger to accommodate shadow and blur)
    # Add extra padding for blur to prevent clipping
    padding = shadow_blur + 5  # Extra padding to ensure shadow isn't clipped
    total_width = img.width + shadow_offset + padding * 2
    total_height = img.height + shadow_offset + padding * 2
    shadow = Image.new('RGBA', (total_width, total_height), (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    
    # Draw shadow rectangle (offset down and right from image position)
    # The shadow should be at (padding + shadow_offset, padding + shadow_offset)
    shadow_x = padding + shadow_offset
    shadow_y = padding + shadow_offset
    shadow_draw.rectangle(
        [(shadow_x, shadow_y), 
         (shadow_x + img.width, shadow_y + img.height)],
        fill=(0, 0, 0, shadow_opacity)
    )
    
    # Blur the shadow
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=shadow_blur))
    
    # Create final image with shadow
    result = Image.new('RGBA', shadow.size, (0, 0, 0, 0))
    # Paste shadow first
    result.paste(shadow, (0, 0), shadow)
    # Then paste the image on top at (padding, padding) - above and left of shadow
    result.paste(img, (padding, padding), img)
    
    return result


def create_wallpaper(album_covers, output_path, bg_color=(240, 240, 240), 
                     use_shadow=True, spacing_pixels=200):
    """
    Create the wallpaper by arranging album covers on a background.
    
    Args:
        album_covers: List of PIL Image objects
        output_path: Path to save the output JPEG
        bg_color: RGB tuple for background color
        use_shadow: Whether to add drop shadows
        spacing_pixels: Pixels between images
    """
    canvas_width = 7680
    canvas_height = 2160
    
    # Filter out None covers
    valid_covers = [cover for cover in album_covers if cover is not None]
    if not valid_covers:
        print("Error: No valid album covers found!")
        return None
    
    # Calculate dimensions for each cover
    # First, account for shadows if enabled (they add extra space)
    if use_shadow:
        shadow_offset = 20  # Doubled
        shadow_blur = 40  # Doubled
        shadow_padding = shadow_blur + 5  # Must match add_drop_shadow function
        # Shadow function creates: img.width + shadow_offset + padding * 2
        # So extra space per cover = shadow_offset + padding * 2
        shadow_space_per_cover = shadow_offset + (shadow_padding * 2)
    else:
        shadow_space_per_cover = 0
    
    # Account for spacing: (n-1) * spacing_pixels between n covers
    # Also account for half spacing on left and right (spacing_pixels total)
    # And account for shadow space
    total_spacing = (len(valid_covers) - 1) * spacing_pixels + spacing_pixels  # margins
    total_shadow_space = len(valid_covers) * shadow_space_per_cover
    available_width = canvas_width - total_spacing - total_shadow_space
    
    # Ensure we have positive available width
    if available_width <= 0:
        print(f"Error: Canvas too small for {len(valid_covers)} covers with shadows and spacing")
        return None
    
    # Calculate cover size (square, fit to height with some padding)
    cover_size = min(
        available_width // len(valid_covers),
        canvas_height - 200  # Leave some padding top/bottom
    )
    
    # Resize all covers to the same size
    resized_covers = []
    for cover in valid_covers:
        # Resize and crop to fill square (no white borders)
        # Calculate scaling to cover the entire square
        cover_ratio = cover.width / cover.height
        if cover_ratio > 1.0:  # Wider than tall
            # Scale to cover height, then crop width
            new_height = cover_size
            new_width = int(cover_size * cover_ratio)
        else:  # Taller than wide or square
            # Scale to cover width, then crop height
            new_width = cover_size
            new_height = int(cover_size / cover_ratio)
        
        # Resize the image
        cover_resized = cover.resize((new_width, new_height), Image.Resampling.LANCZOS)
        
        # Crop to square (center crop)
        left = (new_width - cover_size) // 2
        top = (new_height - cover_size) // 2
        right = left + cover_size
        bottom = top + cover_size
        square_cover = cover_resized.crop((left, top, right, bottom))
        
        # Add drop shadow if requested (before converting to RGB)
        if use_shadow:
            # Convert to RGBA for shadow
            if square_cover.mode != 'RGBA':
                square_cover = square_cover.convert('RGBA')
            square_cover = add_drop_shadow(square_cover)
        else:
            # Convert to RGB if no shadow
            if square_cover.mode != 'RGB':
                square_cover = square_cover.convert('RGB')
        
        resized_covers.append(square_cover)
    
    # Create canvas
    canvas = Image.new('RGB', (canvas_width, canvas_height), bg_color)
    
    # Calculate dimensions accounting for shadows
    if use_shadow:
        shadow_offset = 20  # Doubled
        shadow_blur = 40  # Doubled
        shadow_padding = shadow_blur + 5  # Must match padding in add_drop_shadow
        # Shadow function returns: cover_size + shadow_offset + padding * 2
        actual_cover_size = cover_size + shadow_offset + (shadow_padding * 2)
    else:
        actual_cover_size = cover_size
    
    # Calculate starting position (centered vertically)
    y_center = (canvas_height - actual_cover_size) // 2
    
    # Calculate starting x position
    # Leave half spacing on left and right
    # Total content width = images + spaces between = len*size + (len-1)*spacing
    content_width = len(resized_covers) * actual_cover_size + (len(resized_covers) - 1) * spacing_pixels
    # Total width needed including margins on both sides
    total_width_needed = content_width + spacing_pixels  # spacing_pixels total (half on each side)
    
    # Position with exactly half spacing on each side
    # Start at spacing_pixels/2 from left edge
    x_position = spacing_pixels // 2
    
    # Verify the layout fits (it should now, since we accounted for shadows in cover_size calculation)
    if total_width_needed > canvas_width:
        # This shouldn't happen, but if it does, adjust
        print(f"Warning: Content width ({total_width_needed}) exceeds canvas width ({canvas_width})")
        # Center it as fallback
        x_position = (canvas_width - content_width) // 2
    
    # Convert canvas to RGBA if we need shadows for proper alpha compositing
    if use_shadow:
        canvas = canvas.convert('RGBA')
    
    # Place covers left to right
    for cover in resized_covers:
        if use_shadow and cover.mode == 'RGBA':
            # Paste with alpha channel for shadow
            canvas.paste(cover, (x_position, y_center), cover)
        else:
            # Paste without alpha
            canvas.paste(cover, (x_position, y_center))
        
        x_position += actual_cover_size + spacing_pixels
    
    # Convert back to RGB for saving as JPEG
    if canvas.mode == 'RGBA':
        canvas = canvas.convert('RGB')
    
    # Save as JPEG
    canvas.save(output_path, 'JPEG', quality=95)
    print(f"\n✓ Wallpaper saved to: {output_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(
        description='Generate a double-wide 4K wallpaper from four album covers',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        '--background',
        type=str,
        default='#f0f0f0',
        help='Background color in hex format (default: #f0f0f0 - light grey)'
    )
    parser.add_argument(
        '--no-shadow',
        action='store_true',
        help='Disable drop shadows (default: shadows enabled)'
    )
    parser.add_argument(
        '--spacing',
        type=int,
        default=200,
        help='Pixels between album covers (default: 200)'
    )
    parser.add_argument(
        '--output',
        type=str,
        default=None,
        help='Output filename with extension (deprecated, use --image-name instead)'
    )
    parser.add_argument(
        '--image-name',
        type=str,
        default=None,
        help='Output filename without extension (default: generated from artists and albums)'
    )
    parser.add_argument(
        '--artist1',
        type=str,
        default=None,
        help='Artist for album 1 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--album1',
        type=str,
        default=None,
        help='Album name for album 1 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--artist2',
        type=str,
        default=None,
        help='Artist for album 2 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--album2',
        type=str,
        default=None,
        help='Album name for album 2 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--artist3',
        type=str,
        default=None,
        help='Artist for album 3 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--album3',
        type=str,
        default=None,
        help='Album name for album 3 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--artist4',
        type=str,
        default=None,
        help='Artist for album 4 (optional, will prompt if not provided)'
    )
    parser.add_argument(
        '--album4',
        type=str,
        default=None,
        help='Album name for album 4 (optional, will prompt if not provided)'
    )
    
    args = parser.parse_args()
    
    # Parse background color
    try:
        bg_color = hex_to_rgb(args.background)
    except:
        print(f"Error: Invalid background color '{args.background}'. Use hex format like #f0f0f0")
        sys.exit(1)
    
    # Get album information from command line or prompt
    print("=" * 60)
    print("Album Cover Wallpaper Generator")
    print("=" * 60)
    print()
    
    albums = []
    previous_artist = None
    
    # Get command line arguments for each album
    artist_args = [args.artist1, args.artist2, args.artist3, args.artist4]
    album_args = [args.album1, args.album2, args.album3, args.album4]
    
    for i in range(4):
        # Check if artist and album are provided via command line
        artist = artist_args[i]
        album = album_args[i]
        
        # If not both provided, prompt for missing ones
        if not artist or not album:
            if not artist and not album:
                print(f"Album {i+1}:")
            elif not artist:
                print(f"Album {i+1} (album: {album}):")
            else:
                print(f"Album {i+1} (artist: {artist}):")
            
            # For albums 2-4, propose previous artist as default
            if not artist:
                if previous_artist:
                    artist_input = input(f"  Artist [{previous_artist}]: ").strip()
                    artist = artist_input if artist_input else previous_artist
                else:
                    artist = input("  Artist: ").strip()
            
            if not album:
                album = input("  Album name: ").strip()
            
            if not artist or not album:
                print()  # Only print newline if we prompted
        
        albums.append((artist, album))
        previous_artist = artist  # Remember for next iteration
    
    # Determine output filename
    if args.image_name:
        # Use provided image name
        output_filename = args.image_name
    elif args.output:
        # Use provided output (backward compatibility)
        # Remove extension if present
        output_filename = os.path.splitext(args.output)[0]
    else:
        # Generate from artists and albums
        name_parts = []
        for artist, album in albums:
            name_parts.append(normalize_filename(artist))
            name_parts.append(normalize_filename(album))
        output_filename = '-'.join(name_parts)
    
    # Add .jpg extension if not present
    if not output_filename.endswith('.jpg') and not output_filename.endswith('.jpeg'):
        output_filename += '.jpg'
    
    # Fetch album covers
    print("Fetching album covers...")
    print()
    album_covers = []
    for artist, album in albums:
        cover = find_album_cover(artist, album)
        album_covers.append(cover)
    
    # Create wallpaper
    print()
    print("Creating wallpaper...")
    output_path = create_wallpaper(
        album_covers,
        output_filename,
        bg_color=bg_color,
        use_shadow=not args.no_shadow,
        spacing_pixels=args.spacing
    )
    
    if output_path:
        print("\nDone! 🎵")
    else:
        print("\nFailed to create wallpaper.")
        sys.exit(1)


if __name__ == '__main__':
    main()

