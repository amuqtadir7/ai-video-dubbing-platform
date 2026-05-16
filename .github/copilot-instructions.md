# Workspace Instructions: YouTube Video Dubbing & Translation Platform

## Project Overview

A Flask web application that automatically dubs YouTube videos and embedded videos with translated audio and subtitles. The platform:
- Downloads videos from YouTube or accepts file uploads
- Extracts and transcribes audio using AssemblyAI
- Translates transcripts to multiple languages (NLLB-200 model)
- Generates dubbed audio via Azure Text-to-Speech or Coqui TTS
- Re-embeds audio and subtitles back into video

## Architecture

### Core Components

- **`app.py`**: Main Flask application with routes and job orchestration
  - Job store with thread-safe access patterns (`job_lock`, `nllb_lock`)
  - Async job processing with background threads
  - Video/audio processing pipeline functions
  - Translation caching mechanism

- **`utils/subtitle_generator.py`**: Subtitle generation utilities
  - AssemblyAI transcription with speaker diarization
  - Time formatting for SRT files
  - Simple interface: `generate_subtitles(audio_path, language)`

- **`utils/processor.py`**: Legacy/backup processing code
  - Similar functionality to main pipeline
  - Reference implementation (may be outdated)

- **`templates/`**: HTML UI
  - `index.html`: Input form (video URL, file upload, language, voice settings)
  - `result.html`: Job status/download page

- **`static/`**: Static assets
  - `processed/`: Output video storage

### External Dependencies

**Critical Services:**
- **AssemblyAI**: Speech-to-text transcription (requires API key in `.env`)
- **Azure Cognitive Services**: TTS dubbing (`AZURE_SPEECH_KEY`, `AZURE_REGION`)
- **Hugging Face Transformers**: NLLB-200 translation model (auto-downloaded on first use)
- **FFmpeg**: Video/audio codec handling (must be in system PATH)

**Python Libraries:**
- `flask`: Web framework
- `yt-dlp`: YouTube download
- `pydub`: Audio processing
- `pysrt`: Subtitle file handling
- `transformers`: ML models (NLLB tokenizer/model)
- `azure-cognitiveservices-speech`: Azure TTS
- `python-dotenv`: Environment configuration

## Setup & Configuration

### Environment Variables

Create `.env` file in project root:
```env
ASSEMBLYAI_API_KEY=<your-assemblyai-key>
AZURE_SPEECH_KEY=<your-azure-key>
AZURE_REGION=eastasia
COQUI_MODEL_NAME=tts_models/multilingual/multi-dataset/tacotron2-DDC
```

### Python Environments

**Multiple environments are configured:**
- `venv/`: Default Python environment (primary)
- `venv311/`: Python 3.11 (alternative)
- `venv312/`: Python 3.12 (alternative, has more up-to-date dependencies)

**Note:** `venv311` and `venv312` exist for testing compatibility. Prefer active environment or `venv312` for latest dependencies.

### First-Time Setup

```bash
# Activate environment
# On Windows:
& ".\.venv\Scripts\Activate.ps1"
# or
.\.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Ensure FFmpeg is available
# Windows: ffmpeg must be in PATH
# Run setup: python setup_espeak.py (if text-to-speech preprocessing needed)
```

### Dependency Notes

- **Large models**: First run downloads NLLB-200 model (~3GB) automatically
- **FFmpeg**: Required for all video/audio operations
  - Verify: `ffmpeg -version` in terminal
  - Windows setup in `setup_espeak.bat`
- **Azure TTS**: Optional; fallback to Coqui if unavailable

## Running the Application

```bash
# Activate venv
& ".\venv\Scripts\Activate.ps1"

# Run Flask development server
python app.py

# Access at: http://localhost:5000
```

## Key Development Patterns

### Job Processing Pipeline

Jobs follow this state machine:
1. `queued` → 2. `downloading` → 3. `extracting_audio` → 4. `transcribing`
6. `translating` → 6. `synthesizing` → 7. `merging` → 8. `burning_subtitles` → 9. `finished`

Progress updates use `update_job(job_id, status, progress_pct, message)` pattern.

### Thread-Safe Operations

- **Translation cache**: Protected by `nllb_lock` when loading model
- **Job store**: Protected by `job_lock` for all updates
- Use locks when accessing shared state: `with job_lock: ...`

### Language Mapping

NLLB model requires language codes in specific format:
```python
LANG_CODE_MAP = {
    'en': 'eng_Latn',
    'hi': 'hin_Deva',
    'zh': 'zho_Hans',  # Chinese simplified
    # ... full list in app.py
}
```

Always map ISO codes through `LANG_CODE_MAP` before model operations.

### Translation Model

- **Model**: NLLB-200 (supports 200+ languages)
- **Pattern**: `tokenizer.lang_code_to_id[target_nllb]` for language token
- **Caching**: Translations cached to avoid reprocessing
- **Fallback**: Returns original text if translation fails

### API Routes

- `GET /`: Main UI
- `POST /submit`: Submit job (video_url OR video_file + language + voice_gender + quality)
- `GET /status/<job_id>`: Poll job progress
- `GET /download/<filename>`: Download processed video
- `GET /health`: Health check

### Common Operations

**Extract audio from video:**
```python
extract_audio(video_path, output_wav_path)
```

**Transcribe audio:**
```python
transcript = transcribe_audio(audio_path)  # Returns object with .utterances
```

**Generate subtitles (SRT):**
```python
segments = build_segments(transcript, words_per_line=6)
write_srt(segments, output_srt_path, target_language)
```

**Generate dubbed audio:**
```python
generate_dubbed_audio(segments, output_wav_path, language, ref_audio_path, voice_gender)
```

## Important Gotchas & Considerations

### Performance & Resources

- **NLLB model**: Loads into memory (~3-4GB); first load takes 30+ seconds
- **Video processing**: Large files (720p+) take 5-15 minutes to process
- **Concurrent jobs**: Limited by transformer model memory; use `ThreadPoolExecutor` with small max_workers

### API Behavior

- **AssemblyAI API**: ~10s per audio minute; implement retry logic for timeouts
- **Azure TTS**: Batches text in chunks; large transcripts may hit rate limits
- **Coqui TTS**: Slower but runs locally; works without Azure key

### File Management

- **Temporary files**: Cleaned up after job completion in `finally` blocks
- **Work directory**: Created per job at `work/<job_id>/`; deleted after processing
- **Output videos**: Stored in `static/processed/` with format: `processed_<name>_<job_id>.mp4`

### Known Issues

1. **Requirements.txt encoding**: File is UTF-16 encoded; use Python to read it
2. **Coqui integration**: Flag `COQUI_AVAILABLE` hardcoded as `False`; must implement proper detection
3. **Cache busting**: Flask has auto-reload enabled; restart if template changes don't appear
4. **Temporary files**: ~500 `.wav` temp files in root suggests incomplete cleanup; consider running cleanup script

## Testing

```bash
python test_translation.py  # Translation tests
```

## Common Tasks

### Debug Audio Generation
1. Enable logging: Check `update_job()` messages in console
2. Check temp WAV files in work directory before cleanup
3. Verify Azure credentials if TTS fails
4. Try Coqui fallback: Convert to local TTS

### Debug Translation Issues
1. Check `translation_cache` dictionary after first translation
2. Verify language code in `LANG_CODE_MAP`
3. Test with simple strings: "Hello world" should translate
4. NLLB doesn't work with mixed languages well

### Re-process Existing Video
1. Clear `job_store` for old job IDs
2. Prepare input video in `uploads/` folder
3. Call `/submit` endpoint directly or modify job manually

## File Structure Reference

```
├── app.py                        # Main Flask app
├── requirements.txt              # Python dependencies
├── .env                          # API keys (not in repo)
├── setup_espeak.py              # System config
├── templates/
│   ├── index.html               # Input form
│   └── result.html              # Results page
├── static/
│   └── processed/               # Output videos
├── uploads/                     # User uploads
│   └── youtube_downloads/       # Downloaded videos
├── utils/
│   ├── processor.py             # Legacy pipeline
│   └── subtitle_generator.py   # Subtitle utilities
├── work/                        # Temporary work directories (per job)
│   └── <job_id>/
│       ├── source_audio.wav
│       ├── translated_subtitles.srt
│       └── dubbed_audio.wav
└── venv*, downloads/, codes_backup/  # Environments & backups
```

## Next Steps for New Development

1. **Implement proper Coqui detection**: Replace hardcoded `COQUI_AVAILABLE = False`
2. **Add job persistence**: Store job history to database instead of in-memory
3. **Optimize NLLB loading**: Implement model caching across requests
4. **Add advanced subtitle styling**: Support custom fonts, positioning, colors
5. **Implement queue limits**: Prevent memory explosion with unlimited concurrent jobs
