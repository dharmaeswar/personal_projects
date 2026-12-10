package com.dharma.banking.content;

import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Pattern;

/**
 * Customer-facing content publishing service (Hilton Senior Software Engineer
 * Java Full Stack, req 234535, Dec 10 2026): draft -> publish workflow with
 * versioning and a TTL read cache, mirroring a CMS-backed web experience.
 * Only published versions are served; drafts never leak to readers, and
 * publishing invalidates the cached copy so readers see the new version.
 */
public class ContentService {

    public enum Status { DRAFT, PUBLISHED }

    public record ContentPage(String slug, String title, String body,
                              Status status, int version, Instant updatedAt) {}

    private record Cached(ContentPage page, Instant expiresAt) {}

    private static final Pattern SLUG = Pattern.compile("[a-z0-9]+(-[a-z0-9]+)*");

    private final Map<String, ContentPage> pages = new ConcurrentHashMap<>();
    private final Map<String, Cached> cache = new ConcurrentHashMap<>();
    private final Duration cacheTtl;
    private final Clock clock;

    public ContentService(Duration cacheTtl, Clock clock) {
        this.cacheTtl = cacheTtl;
        this.clock = clock;
    }

    /** Creates or replaces a draft. Version increments on every save. */
    public ContentPage saveDraft(String slug, String title, String body) {
        if (slug == null || !SLUG.matcher(slug).matches()) {
            throw new IllegalArgumentException("invalid slug: " + slug);
        }
        if (title == null || title.isBlank() || body == null || body.isBlank()) {
            throw new IllegalArgumentException("title and body are required");
        }
        ContentPage saved = pages.compute(slug, (k, existing) -> new ContentPage(
                slug, title, body, Status.DRAFT,
                existing == null ? 1 : existing.version() + 1, clock.instant()));
        cache.remove(slug);
        return saved;
    }

    /** Publishes the current draft and invalidates any cached copy. */
    public ContentPage publish(String slug) {
        ContentPage current = pages.get(slug);
        if (current == null) {
            throw new IllegalArgumentException("unknown slug: " + slug);
        }
        ContentPage published = new ContentPage(slug, current.title(), current.body(),
                Status.PUBLISHED, current.version(), clock.instant());
        pages.put(slug, published);
        cache.remove(slug);
        return published;
    }

    /** Serves only published pages, through the TTL cache. */
    public Optional<ContentPage> getPublished(String slug) {
        Cached hit = cache.get(slug);
        if (hit != null && clock.instant().isBefore(hit.expiresAt())) {
            return Optional.of(hit.page());
        }
        ContentPage page = pages.get(slug);
        if (page == null || page.status() != Status.PUBLISHED) {
            cache.remove(slug);
            return Optional.empty();
        }
        cache.put(slug, new Cached(page, clock.instant().plus(cacheTtl)));
        return Optional.of(page);
    }

    public int cacheSize() {
        return cache.size();
    }
}
