"""Full HD export settings for Gaussian removal and GianTheViet projects."""

PROFILE_VERSION = "full-hd-h264-crf23-aac128-v1"
# Fit the display aspect ratio, including anamorphic sources, within a square-pixel canvas.
VIDEO_FILTER = ("scale=w='trunc(min(1920,1080*dar)/2)*2':"
                "h='trunc(min(1080,1920/dar)/2)*2':flags=lanczos,"
                "setsar=1,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p")
VIDEO_ARGS = ["-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p"]
AUDIO_ARGS = ["-c:a", "aac", "-b:a", "128k"]


def applies_to_project(video):
    from haizflow.services.huaha_automation import is_gian_the_viet

    return is_gian_the_viet(getattr(video, "project_key", None))
