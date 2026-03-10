"""
Utility Functions

Common utility functions for job ID generation, text cleaning, URL extraction, and Thai date handling.
"""

import re
import time
from datetime import datetime

from shared.logging_config import get_logger


logger = get_logger(__name__)


def generate_job_id() -> str:
    """
    Generate unique job ID.
    
    Returns:
        str: Unique job identifier based on timestamp and hash.
    """
    return f"job_{int(time.time())}_{hash(str(time.time())) % 10000}"


def remove_duplicate_sentences(text: str, similarity_threshold: float = 0.85) -> str:
    """
    Remove duplicate sentences from text.
    
    Args:
        text: Text to process.
        similarity_threshold: Similarity level (0-1) to consider as duplicate.
        
    Returns:
        str: Text with duplicates removed.
    """
    if not text:
        return ""
    
    # Initial cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r',\s*,+', ',', text)  # Remove duplicate commas
    
    # Split sentences by . , | or newline
    sentences = re.split(r'[.,|\n]+', text)
    
    # Filter meaningful sentences (longer than 5 characters)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 5]
    
    if not sentences:
        return text
    
    # Remove exact duplicate sentences
    seen = set()
    unique_sentences = []
    
    for sentence in sentences:
        # Normalize for comparison
        normalized = re.sub(r'\s+', ' ', sentence.lower().strip())
        # Remove punctuation for comparison
        normalized = re.sub(r'[^\w\s\u0E00-\u0E7F]', '', normalized)
        
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique_sentences.append(sentence)
    
    # Rejoin sentences
    result = ' '.join(unique_sentences)
    
    # Final cleanup
    result = re.sub(r'\s+', ' ', result).strip()
    result = re.sub(r'\s*,\s*$', '', result)  # Remove trailing comma
    
    return result


def remove_duplicate_phrases(text: str, min_length: int = 20) -> str:
    """
    Remove long duplicate phrases from text.
    
    Args:
        text: Text to process.
        min_length: Minimum phrase length to check.
        
    Returns:
        str: Text with duplicate phrases removed.
    """
    if not text or len(text) < min_length * 2:
        return text
    
    # Initial cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    
    # Find repeating patterns
    words = text.split()
    
    if len(words) < 5:
        return text
    
    # Check for consecutive duplicate patterns
    i = 0
    cleaned_words = []
    
    while i < len(words):
        # Try to find duplicate pattern (from longest to shortest)
        found_duplicate = False
        
        for length in range(min(20, len(words) - i), 4, -1):
            if i + length * 2 <= len(words):
                pattern = words[i:i + length]
                next_chunk = words[i + length:i + length * 2]
                
                # Compare if pattern is duplicate
                if pattern == next_chunk:
                    # Found duplicate pattern, keep only first occurrence
                    cleaned_words.extend(pattern)
                    i += length * 2
                    found_duplicate = True
                    break
        
        if not found_duplicate:
            cleaned_words.append(words[i])
            i += 1
    
    result = ' '.join(cleaned_words)
    
    # Final cleanup
    result = re.sub(r'\s+', ' ', result).strip()
    result = re.sub(r'\s*,\s*$', '', result)
    
    return result


def find_and_remove_repeating_substrings(text: str, min_length: int = 20) -> str:
    """
    Find and remove repeating substrings while keeping unique parts.
    
    Example: "ABC ABC DEF" -> "ABC DEF"
    
    Args:
        text: Text to check for repeating patterns.
        min_length: Minimum substring length to check.
        
    Returns:
        str: Text with repeating patterns removed, unique parts kept.
    """
    if not text or len(text) < min_length * 2:
        return text
    
    text = text.strip()
    
    # Try to find consecutive duplicate patterns
    for length in range(len(text) // 2, min_length - 1, -1):
        pattern = text[:length].strip()
        
        if not pattern:
            continue
        
        # Check if text starts with "pattern pattern"
        # and if there's additional content after the duplicates
        pos = 0
        matches = []
        
        while pos < len(text):
            remaining = text[pos:].strip()
            
            # Try to match with pattern
            if remaining.startswith(pattern):
                matches.append(pos)
                pos += len(pattern)
                # Skip whitespace/comma
                while pos < len(text) and text[pos] in ' ,':
                    pos += 1
            else:
                # No match, stop searching for pattern
                break
        
        # If found pattern repeated more than once
        if len(matches) >= 2:
            # Keep pattern once + remaining content (non-duplicate)
            remaining_text = text[pos:].strip()
            
            if remaining_text:
                # Has additional content, keep both pattern and content
                return f"{pattern} {remaining_text}".strip()
            else:
                # No additional content, all duplicates, keep only pattern
                return pattern.strip()
    
    return text.strip()


def clean_caption(text: str) -> str:
    """
    Clean caption by removing duplicate text (sentences and phrases).
    
    Main function for caption cleaning pipeline:
    1. Remove repeating substrings
    2. Remove duplicate phrases
    3. Remove duplicate sentences
    4. Final cleanup
    
    Args:
        text: Text to clean.
        
    Returns:
        str: Cleaned text without duplicates.
    """
    if not text:
        return ""
    
    # Step 1: Find and remove repeating substrings (e.g., "ABC ABC ABC" -> "ABC")
    text = find_and_remove_repeating_substrings(text, min_length=15)
    
    # Step 2: Remove duplicate phrases (large blocks)
    text = remove_duplicate_phrases(text, min_length=5)
    
    # Step 3: Remove duplicate sentences
    text = remove_duplicate_sentences(text)
    
    # Step 4: Additional cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r',\s*,+', ',', text)  # Remove duplicate commas
    text = re.sub(r'\s*,\s*$', '', text)  # Remove trailing comma
    text = re.sub(r'^\s*,\s*', '', text)  # Remove leading comma
    
    return text


def extract_links_from_caption(caption: str) -> tuple[str, list[str]]:
    """
    Extract URLs from caption and return cleaned caption with links list.
    
    Strategy:
    - Find URLs by multiple regex patterns (scheme/www/bare/known)
    - Normalize and deduplicate links (preserve order)
    - Remove links from caption safely
    
    Args:
        caption: Caption text.
        
    Returns:
        tuple: (caption_without_links, list_of_links)
    """
    if not caption:
        return "", []
    
    # Lead and trail punctuation for URL stripping
    _LEAD_PUNCT = '([{"\'<'
    _TRAIL_PUNCT = '.,!?;:)]}»"\'…'
    
    # URL regex patterns
    _SCHEME_URL_RE = re.compile(
        r"""(?xi)
        \bhttps?://
        [^\s<>"'\]\[{}()]+
        """
    )
    
    _WWW_URL_RE = re.compile(
        r"""(?xi)
        \bwww\.
        [^\s<>"'\]\[{}()]+
        """
    )
    
    _BARE_DOMAIN_RE = re.compile(
        r"""(?xi)
        (?<!@)
        \b
        (?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+
        (?:[a-z]{2,}|xn--[a-z0-9-]{2,})
        (?:/[^\s<>"'\]\[{}()]*)?
        """
    )
    
    _KNOWN_DOMAIN_RE = re.compile(
        r"""(?xi)
        (?<!@)\b
        (?:
            bit\.ly
            |t\.co
            |tinyurl\.com
            |goo\.gl
            |rebrand\.ly
            |cutt\.ly
            |rb\.gy
            |lnkd\.in
            |linktr\.ee
            |lin\.ee
            |line\.me
            |liff\.line\.me
            |instagram\.com
            |ig\.me
            |fb\.me
            |m\.me
            |tokopedia\.com
            |tiktok\.com
            |vt\.tiktok\.com
            |youtu\.be
            |youtube\.com
            |wa\.me
        )
        (?:/[^\s<>"'\]\[{}()]*)?
        """
    )
    
    def _strip_url_wrappers(u: str) -> str:
        """Strip punctuation wrappers around URLs."""
        return u.strip().lstrip(_LEAD_PUNCT).rstrip(_TRAIL_PUNCT)
    
    def _ensure_scheme(u: str) -> str:
        """Ensure the URL has a scheme; default to https://."""
        u = u.strip()
        if u.startswith("www."):
            return "https://" + u
        if re.match(r"(?i)^https?://", u):
            return u
        return "https://" + u
    
    # Collect candidates from all patterns
    matches = []
    for rx in (_SCHEME_URL_RE, _WWW_URL_RE, _KNOWN_DOMAIN_RE, _BARE_DOMAIN_RE):
        matches.extend([m.group(0) for m in rx.finditer(caption)])
    
    if not matches:
        return caption, []
    
    # Normalize + dedup while preserving order
    links = []
    seen = set()
    
    for raw in matches:
        u = _strip_url_wrappers(raw)
        if not u:
            continue
        u = _ensure_scheme(u)
        
        # Final sanity: reject things that still look like email artifacts
        if "@" in u.split("://", 1)[-1].split("/", 1)[0]:
            continue
        
        if u not in seen:
            seen.add(u)
            links.append(u)
    
    # Remove links from caption
    cleaned = caption
    for rx in (_SCHEME_URL_RE, _WWW_URL_RE, _KNOWN_DOMAIN_RE, _BARE_DOMAIN_RE):
        cleaned = rx.sub(" ", cleaned)
    
    # Normalize whitespace
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    
    return cleaned, links


# Thai month abbreviations mapping
THAI_MONTHS = {
    1: "ม.ค.", 2: "ก.พ.", 3: "มี.ค.", 4: "เม.ย.",
    5: "พ.ค.", 6: "มิ.ย.", 7: "ก.ค.", 8: "ส.ค.",
    9: "ก.ย.", 10: "ต.ค.", 11: "พ.ย.", 12: "ธ.ค."
}

# Reverse mapping for parsing
THAI_MONTHS_REVERSE = {v: k for k, v in THAI_MONTHS.items()}


def format_thai_date(dt) -> str:
    """
    Format datetime as Thai Buddhist calendar date string.
    
    Example: datetime(2025, 2, 6) -> "6 ก.พ. 68"
    
    Args:
        dt: datetime object or None
        
    Returns:
        str: Formatted Thai date string or empty string if dt is None
    """
    if dt is None:
        return ""
    
    if not isinstance(dt, datetime):
        return ""
    
    day = dt.day
    month_abbr = THAI_MONTHS.get(dt.month, "")
    # Buddhist year = Gregorian year + 543, show only last 2 digits
    thai_year = (dt.year + 543) % 100
    
    return f"{day} {month_abbr} {thai_year:02d}"


def parse_thai_date(date_str: str):
    """
    Parse Thai date string to datetime object.
    
    Supports both 2-digit and 4-digit Buddhist year formats.
    
    Examples:
        "1 ก.พ. 69" -> datetime(2026, 2, 1)
        "15 พ.ย. 68" -> datetime(2025, 11, 15)
        "1 ม.ค. 2568" -> datetime(2025, 1, 1)
    
    Args:
        date_str: Thai date string in format "DD MMM YY" or "DD MMM YYYY"
        
    Returns:
        datetime: Parsed datetime object or None if parsing fails
    """
    if not date_str or not isinstance(date_str, str):
        return None
    
    try:
        date_str = str(date_str).strip()
        
        # Find month abbreviation
        month_num = None
        for abbr, num in THAI_MONTHS_REVERSE.items():
            if abbr in date_str:
                month_num = num
                break
        
        if not month_num:
            logger.warning(f"Could not find Thai month in date string: '{date_str}'")
            return None
        
        # Extract day and year
        parts = date_str.split()
        if len(parts) < 3:
            logger.warning(f"Invalid Thai date format (expected 3 parts): '{date_str}'")
            return None
        
        day = int(parts[0])
        year_str = parts[2]
        
        # Parse year (could be 2 digits or 4 digits)
        year = int(year_str)
        if year < 100:  # 2-digit year (e.g., "68" for Buddhist year 2568)
            # Convert: 68 -> 2568 (Buddhist) -> 2025 (Gregorian)
            year = 2500 + year - 543
        else:  # 4-digit Buddhist year (e.g., "2568")
            year = year - 543  # Convert to Gregorian
        
        return datetime(year, month_num, day)
        
    except ValueError as e:
        logger.warning(f"Failed to parse Thai date '{date_str}': {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error parsing Thai date '{date_str}': {e}")
        return None
