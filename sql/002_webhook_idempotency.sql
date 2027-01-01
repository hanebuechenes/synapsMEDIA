CREATE UNIQUE INDEX IF NOT EXISTS uq_posts_brain_product_slug
  ON synaps_media.posts (brain_product_slug)
  WHERE brain_product_slug IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_post_targets_post_channel
  ON synaps_media.post_targets (post_id, channel);
