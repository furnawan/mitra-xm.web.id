#!/usr/bin/env python3
"""SEO audit for static HTML site. Outputs seo_audit_report.json + console summary."""

import os
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from collections import Counter

domain = "https://mitra-xm.web.id"

def find_all_html_files(root="."):
    """Recursively find all .html files, skip dist/.git/assets/vendors."""
    exclude_dirs = {".git", ".github", ".wrangler", "assets", "vendors", "node_modules"}
    html_files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in exclude_dirs]
        for f in filenames:
            if f.endswith(".html"):
                html_files.append(os.path.join(dirpath, f))
    return sorted(html_files)

def extract_meta_tag(html, meta_name):
    """Extract meta tag value by name attribute. Order-independent regex."""
    pattern = r'<meta\s+(?:[^>]*?\s+)?name=["\']' + re.escape(meta_name) + r'["\'][\s>]+(?:[^>]*?\s+)?content=["\']([^"\']*)["\']'
    match = re.search(pattern, html, re.IGNORECASE)
    if match:
        return match.group(1)
    return None

def extract_og_tag(html, prop_name):
    """Extract og: property tag."""
    pattern = r'<meta\s+(?:[^>]*?\s+)?property=["\']og:' + re.escape(prop_name) + r'["\\']\s+(?:[^>]*?\s+)?content=["\']([^"\']*)["\']'
    match = re.search(pattern, html, re.IGNORECASE)
    if match:
        return match.group(1)
    return None

def extract_title(html):
    """Extract page title."""
    match = re.search(r'<title>([^<]+)</title>', html, re.IGNORECASE)
    return match.group(1) if match else None

def extract_headings(html):
    """Count H1, H2, H3 tags and extract H1 text."""
    h1_count = len(re.findall(r'<h1[^>]*>', html, re.IGNORECASE))
    h1_match = re.search(r'<h1[^>]*>([^<]+)</h1>', html, re.IGNORECASE)
    h1_text = h1_match.group(1) if h1_match else ""
    h2_count = len(re.findall(r'<h2[^>]*>', html, re.IGNORECASE))
    h3_count = len(re.findall(r'<h3[^>]*>', html, re.IGNORECASE))
    return h1_count, h1_text, h2_count, h3_count

def extract_images(html):
    """Count images, check for alt text."""
    img_tags = re.findall(r'<img[^>]*>', html, re.IGNORECASE)
    total_imgs = len(img_tags)
    imgs_with_alt = sum(1 for img in img_tags if re.search(r'alt=', img, re.IGNORECASE))
    return total_imgs, imgs_with_alt

def extract_links(html):
    """Count internal and external links."""
    links = re.findall(r'href=["\']([^"\']+)["\']', html, re.IGNORECASE)
    internal = sum(1 for url in links if url.startswith(("/", "#")) or domain in url)
    external = len(links) - internal
    return internal, external

def extract_jsonld(html):
    """Count JSON-LD schema blocks."""
    jsonld_count = len(re.findall(r'<script[^>]*type=["\']application/ld\+json["\']', html, re.IGNORECASE))
    return jsonld_count

def extract_breadcrumb(html):
    """Check if breadcrumb schema exists."""
    return 1 if re.search(r'BreadcrumbList', html, re.IGNORECASE) else 0

def word_count(html):
    """Extract visible text word count."""
    text = re.sub(r'<[^>]+>', '', html)
    text = re.sub(r'\s+', ' ', text).strip()
    words = text.split()
    return len(words)

def calculate_score(file_data):
    """Calculate SEO score 0-10 based on rubric."""
    score = 0
    issues = []
    
    title = file_data.get("title", "")
    desc = file_data.get("description", "")
    
    # Title (1 pt): 45-62 chars ideal
    if title:
        title_len = len(title)
        if 45 <= title_len <= 62:
            score += 1
        else:
            issues.append(f"title_length_{title_len}")
    else:
        issues.append("missing_title")
    
    # Description (1 pt): 120-165 chars ideal
    if desc:
        desc_len = len(desc)
        if 120 <= desc_len <= 165:
            score += 1
        else:
            issues.append(f"description_length_{desc_len}")
    else:
        issues.append("missing_description")
    
    # Canonical (0.5 pt)
    canonical = file_data.get("canonical", "")
    if canonical and canonical.startswith("http"):
        score += 0.5
    elif not canonical:
        issues.append("missing_canonical")
    
    # Viewport (0.5 pt)
    viewport = file_data.get("viewport", "")
    if "device-width" in viewport:
        score += 0.5
    else:
        issues.append("missing_viewport")
    
    # OG tags (0.5 pt): >= 5
    og_count = sum(1 for k in file_data if k.startswith("og_"))
    if og_count >= 5:
        score += 0.5
    else:
        issues.append(f"og_tags_{og_count}")
    
    # JSON-LD (0.5 pt): >= 1
    if file_data.get("jsonld_count", 0) >= 1:
        score += 0.5
    else:
        issues.append("missing_jsonld")
    
    # H1 (0.5 pt): exactly 1
    if file_data.get("h1_count") == 1:
        score += 0.5
    else:
        issues.append(f"h1_count_{file_data.get('h1_count', 0)}")
    
    # Content depth (1 pt)
    words = file_data.get("word_count", 0)
    if words >= 1500:
        score += 1
    elif words >= 1000:
        score += 0.75
    elif words >= 700:
        score += 0.5
    else:
        issues.append(f"content_too_short_{words}")
    
    # Internal links (1 pt)
    internal_links = file_data.get("internal_links", 0)
    if internal_links >= 10:
        score += 1
    elif internal_links >= 4:
        score += 0.5
    else:
        issues.append(f"internal_links_{internal_links}")
    
    # Images (0.5 pt)
    if file_data.get("total_images", 0) >= 1:
        score += 0.5
    else:
        issues.append("no_images")
    
    return round(score, 2), issues

def audit_file(file_path):
    """Audit a single HTML file."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        html = f.read()
    
    title = extract_title(html)
    description = extract_meta_tag(html, "description")
    canonical = extract_meta_tag(html, "canonical")
    viewport = extract_meta_tag(html, "viewport")
    h1_count, h1_text, h2_count, h3_count = extract_headings(html)
    total_images, images_with_alt = extract_images(html)
    internal_links, external_links = extract_links(html)
    jsonld_count = extract_jsonld(html)
    breadcrumb_count = extract_breadcrumb(html)
    words = word_count(html)
    
    file_data = {
        "file": file_path.lstrip("./"),
        "title": title or "",
        "title_length": len(title) if title else 0,
        "description": description or "",
        "description_length": len(description) if description else 0,
        "canonical": canonical or "",
        "viewport": viewport or "",
        "h1_count": h1_count,
        "h1_text": h1_text,
        "h2_count": h2_count,
        "h3_count": h3_count,
        "total_images": total_images,
        "images_with_alt": images_with_alt,
        "internal_links": internal_links,
        "external_links": external_links,
        "jsonld_count": jsonld_count,
        "breadcrumb_count": breadcrumb_count,
        "word_count": words,
    }
    
    # Add OG tags
    for prop in ["title", "description", "image", "type", "url"]:
        val = extract_og_tag(html, prop)
        if val:
            file_data[f"og_{prop}"] = val
    
    score, issues = calculate_score(file_data)
    file_data["score"] = score
    file_data["issues"] = issues
    
    return file_data

def main():
    """Main audit workflow."""
    html_files = find_all_html_files()
    print(f"Found {len(html_files)} HTML files")
    
    report = {
        "total_files": len(html_files),
        "files": [],
        "issues_summary": {},
    }
    
    scores = []
    all_issues = []
    
    for file_path in html_files:
        try:
            file_data = audit_file(file_path)
            report["files"].append(file_data)
            scores.append(file_data["score"])
            all_issues.extend(file_data.get("issues", []))
        except Exception as e:
            print(f"Error auditing {file_path}: {e}")
    
    # Summarize issues
    issue_counts = Counter(all_issues)
    report["issues_summary"] = dict(issue_counts)
    report["average_score"] = round(sum(scores) / len(scores), 2) if scores else 0
    report["min_score"] = min(scores) if scores else 0
    report["max_score"] = max(scores) if scores else 0
    
    # Save JSON
    with open("seo_audit_report.json", "w") as f:
        json.dump(report, f, indent=2)
    
    # Console summary
    print(f"\n=== SEO AUDIT REPORT ===")
    print(f"Total files: {report['total_files']}")
    print(f"Avg score: {report['average_score']}")
    print(f"Min/Max: {report['min_score']}/{report['max_score']}")
    print(f"\nTop Issues:")
    for issue, count in sorted(issue_counts.items(), key=lambda x: -x[1])[:10]:
        print(f"  {issue}: {count}")
    
    print(f"\nReport saved to seo_audit_report.json")

if __name__ == "__main__":
    main()
