import os
import re
import uuid
import threading
import subprocess
import time
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from transformers import NllbTokenizer
import yt_dlp
from flask import Flask, request, render_template, send_from_directory, jsonify
import assemblyai as aai
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM, NllbTokenizer
import pysrt
from pydub import AudioSegment
from pydub.effects import normalize, compress_dynamic_range, low_pass_filter, high_pass_filter
from dotenv import load_dotenv

COQUI_AVAILABLE = False

try:
    import azure.cognitiveservices.speech as speechsdk
    AZURE_AVAILABLE = True
except ImportError:
    speechsdk = None
    AZURE_AVAILABLE = False
load_dotenv()

app = Flask(__name__)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['OUTPUT_FOLDER'] = 'static/processed'
app.config['WORK_DIR'] = 'work'
app.config['ALLOWED_VIDEO_EXTENSIONS'] = {'mp4', 'avi', 'mov', 'mkv'}
app.config['ALLOWED_AUDIO_EXTENSIONS'] = {'wav', 'mp3', 'ogg', 'm4a', 'flac'}
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024
app.config['COQUI_MODEL_NAME'] = os.getenv('COQUI_MODEL_NAME', 'tts_models/multilingual/multi-dataset/tacotron2-DDC')

AZURE_SPEECH_KEY = os.getenv('AZURE_SPEECH_KEY', '')
AZURE_REGION = os.getenv('AZURE_REGION', 'eastasia')
aai.settings.api_key = os.getenv('ASSEMBLYAI_API_KEY', '')

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['OUTPUT_FOLDER'], exist_ok=True)
os.makedirs(app.config['WORK_DIR'], exist_ok=True)

translation_cache = {}
job_store = {}
job_lock = threading.Lock()
nllb_lock = threading.Lock()
nllb_translator = None

# NLLB language code mapping from ISO 639-1 to NLLB format
LANG_CODE_MAP = {
    'en': 'eng_Latn',
    'hi': 'hin_Deva',
    'te': 'tel_Telu',
    'ta': 'tam_Taml',
    'bn': 'ben_Beng',
    'mr': 'mar_Deva',
    'ur': 'urd_Arab',
    'es': 'spa_Latn',
    'fr': 'fra_Latn',
    'de': 'deu_Latn',
    'ja': 'jpn_Jpan',
    'ko': 'kor_Hang',
    'zh': 'zho_Hans',
    'pt': 'por_Latn',
    'ru': 'rus_Cyrl',
    'ar': 'arb_Arab',
    'it': 'ita_Latn',
    'nl': 'nld_Latn',
    'pl': 'pol_Latn',
    'tr': 'tur_Latn',
}

# ================= UTIL FUNCTIONS =================

def log(message: str):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {message}")


def sanitize_filename(filename: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', '', filename).strip()


def allowed_extension(filename: str, allowed_set: set[str]) -> bool:
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in allowed_set


def format_time(ms: int) -> str:
    total_ms = int(ms)
    hours = total_ms // 3600000
    minutes = (total_ms % 3600000) // 60000
    seconds = (total_ms % 60000) // 1000
    milliseconds = total_ms % 1000
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def ensure_ffmpeg_available():
    if shutil.which('ffmpeg') is None:
        raise RuntimeError('ffmpeg is required and was not found in PATH.')





def update_job(job_id: str, status: str, progress: int, message: str, extra: dict | None = None):
    with job_lock:
        job = job_store.get(job_id, {})
        job.update({
            'status': status,
            'progress': progress,
            'message': message,
            'updated_at': time.time(),
        })
        if extra:
            job.update(extra)
        job_store[job_id] = job
    log(f"job={job_id} status={status} progress={progress}% message={message}")


def create_job(video_url: str, upload_path: str | None, ref_audio_path: str | None, language: str, voice_gender: str, quality: str) -> str:
    job_id = uuid.uuid4().hex
    job_store[job_id] = {
        'status': 'queued',
        'progress': 0,
        'message': 'Queued for processing',
        'video_url': video_url,
        'upload_path': upload_path,
        'reference_audio': ref_audio_path,
        'language': language,
        'voice_gender': voice_gender,
        'quality': quality,
        'output_url': None,
        'error': None,
        'started_at': time.time(),
    }
    return job_id


def get_job(job_id: str) -> dict:
    with job_lock:
        return job_store.get(job_id, {'status': 'unknown', 'progress': 0, 'message': 'Job ID not found'})


def set_job_error(job_id: str, error_message: str):
    update_job(job_id, 'failed', 100, error_message, {'error': error_message})

# ================= SERVICES =================









# ================= SERVICES =================

def download_youtube_video(url: str, quality: str = 'best', download_path: str = './downloads') -> str:
    os.makedirs(download_path, exist_ok=True)
    quality_map = {
        '360p': 'best[height<=360]',
        '480p': 'best[height<=480]',
        '720p': 'best[height<=720]',
        '1080p': 'best[height<=1080]',
        'best': 'best',
    }
    fmt = quality_map.get(quality, 'best')
    ydl_opts = {
        'outtmpl': os.path.join(download_path, '%(title)s.%(ext)s'),
        'restrictfilenames': True,
        'format': fmt,
        'merge_output_format': 'mp4',
        'no_warnings': False,
        'extract_flat': False,
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if isinstance(info, dict):
                if 'requested_downloads' in info and info['requested_downloads']:
                    downloads = info['requested_downloads']
                    if isinstance(downloads, list) and len(downloads) > 0:
                        filepath = downloads[0].get('filepath')
                        if filepath and os.path.exists(filepath):
                            return filepath
                if 'title' in info and 'ext' in info:
                    sanitized_title = re.sub(r'[\\/*?:"<>|]', '', info['title'])
                    constructed_path = os.path.join(download_path, f"{sanitized_title}.{info['ext']}")
                    if os.path.exists(constructed_path):
                        return constructed_path
                prepared_path = ydl.prepare_filename(info)
                if os.path.exists(prepared_path):
                    return prepared_path
            raise RuntimeError('Downloaded file not found. Check download_path: {}'.format(download_path))
    except Exception as e:
        raise RuntimeError(f'YouTube download failed: {str(e)}')


def merge_video_with_audio(video_path: str, audio_path: str, output_path: str) -> str:
    cmd = [
        'ffmpeg', '-y',
        '-i', video_path,
        '-i', audio_path,
        '-c:v', 'copy',
        '-c:a', 'aac',
        '-b:a', '192k',
        '-map', '0:v:0',
        '-map', '1:a:0',
        '-shortest',
        '-movflags', '+faststart',
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f'Audio merge failed: {result.stderr}')
    return output_path


def embed_subtitles(video_path: str, srt_path: str, output_video: str) -> str:
    path = os.path.abspath(srt_path).replace('\\', '\\\\').replace(':', '\\:').replace("'", "\\'")
    cmd = [
        'ffmpeg', '-y',
        '-i', video_path,
        '-vf', f"subtitles='{path}':si=0",
        '-sub_charenc', 'UTF-8',
        '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast',
        '-c:a', 'copy',
        '-movflags', '+faststart',
        output_video,
    ]
    subprocess.run(cmd, check=True)
    return output_video

# ================= PIPELINE FUNCTIONS =================

def download_video(url: str, quality: str, destination: str) -> str:
    ensure_ffmpeg_available()
    return download_youtube_video(url, quality, download_path=destination)


def save_upload(file_storage, destination_folder: str) -> str:
    filename = sanitize_filename(file_storage.filename)
    path = os.path.join(destination_folder, filename)
    file_storage.save(path)
    return path


def extract_audio(video_path: str, output_path: str) -> str:
    ensure_ffmpeg_available()
    cmd = [
        'ffmpeg', '-y', '-i', video_path,
        '-vn', '-acodec', 'pcm_s16le', '-ar', '22050',
        '-af', 'volume=2.0', output_path
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not os.path.exists(output_path):
        raise RuntimeError(f'Audio extraction failed: {result.stderr}')
    return output_path


def transcribe_audio(audio_path: str):
    config = aai.TranscriptionConfig(speaker_labels=True, boost_param='high')
    transcriber = aai.Transcriber()
    transcript = transcriber.transcribe(audio_path, config)
    if transcript.error:
        raise RuntimeError(f'Transcription failed: {transcript.error}')
    if not transcript.utterances:
        raise RuntimeError('No speech detected in audio.')
    return transcript


def load_nllb_translator():
    global nllb_translator
    if nllb_translator is not None:
        return nllb_translator
    with nllb_lock:
        if nllb_translator is not None:
            return nllb_translator
        log('Loading NLLB-200 translator model...')
        try:
            

            tokenizer = NllbTokenizer.from_pretrained('facebook/nllb-200-distilled-600M')
            # tokenizer = AutoTokenizer.from_pretrained('facebook/nllb-200-distilled-600M')
            model = AutoModelForSeq2SeqLM.from_pretrained('facebook/nllb-200-distilled-600M')
            nllb_translator = {'tokenizer': tokenizer, 'model': model}
            # Test the translator
            # For NLLB, prepend the target language token to the input
            tgt_lang_token = '__hin_Deva__'
            input_text = f'{tgt_lang_token} Hello'
            inputs = tokenizer(input_text, return_tensors='pt')
            translated_tokens = model.generate(**inputs, max_length=512)
            test_result = tokenizer.batch_decode(translated_tokens, skip_special_tokens=True)[0]
            log(f'NLLB test translation: "Hello" -> "{test_result}"')
            log('NLLB-200 translator ready')
        except Exception as e:
            log(f'Failed to load NLLB: {e}')
            raise
    return nllb_translator





# def translate_text_cached(text: str, target_lang: str) -> str:
#     if target_lang == 'en' or not text.strip():
#         log(f'Translation skipped: target_lang={target_lang}, text empty={not text.strip()}')
#         return text
#     key = (text.strip(), target_lang)
#     if key in translation_cache:
#         log(f'Translation from cache: "{text}" -> "{translation_cache[key]}"')
#         return translation_cache[key]
    
#     # Map language code to NLLB format
#     target_nllb = LANG_CODE_MAP.get(target_lang.lower().split('-')[0], target_lang)
#     log(f'Translating "{text}" from eng_Latn to {target_nllb}')
    
#     try:
#         translator = load_nllb_translator()
#         tokenizer = translator['tokenizer']
#         model = translator['model']
        
#         # For NLLB, prepend the target language token to the input
#         tgt_lang_token = f'__{target_nllb}__'
#         input_text = f'{tgt_lang_token} {text}'
#         inputs = tokenizer(input_text, return_tensors='pt')
#         translated_tokens = model.generate(**inputs, max_length=512)
#         translated = tokenizer.batch_decode(translated_tokens, skip_special_tokens=True)[0]
#         log(f'Translation result: "{translated}"')
        
#         # Check if translation is different from original
#         if translated.strip() == text.strip():
#             log(f'WARNING: Translation returned same text as input!')
#     except Exception as exc:
#         log(f'NLLB translation failed for "{text[:50]}": {exc}. Using original text.')
#         translated = text
    
#     translation_cache[key] = translated
#     return translated
def translate_text_cached(text: str, target_lang: str) -> str:
    if target_lang == 'en' or not text.strip():
        return text

    key = (text.strip(), target_lang)
    if key in translation_cache:
        return translation_cache[key]

    target_nllb = LANG_CODE_MAP.get(target_lang.lower().split('-')[0], target_lang)

    try:
        translator = load_nllb_translator()
        tokenizer = translator['tokenizer']
        model = translator['model']

        tokenizer.src_lang = "eng_Latn"

        inputs = tokenizer(text, return_tensors="pt")

        translated_tokens = model.generate(
            **inputs,
            forced_bos_token_id=tokenizer.convert_tokens_to_ids(target_nllb),
            max_length=512
        )

        translated = tokenizer.batch_decode(translated_tokens, skip_special_tokens=True)[0]

    except Exception as exc:
        print(f"NLLB error: {exc}")
        translated = text

    translation_cache[key] = translated
    return translated

def translate_text(text: str, target_lang: str) -> str:
    """Alias for translate_text_cached for compatibility"""
    return translate_text_cached(text, target_lang)





def build_segments(transcript) -> list[dict]:
    """Sentence-based segmentation: split utterances into readable subtitle lines with proportional timing"""
    segments = []
    index = 1

    for utterance in transcript.utterances:
        speaker = utterance.speaker
        text = utterance.text.strip()
        
        if not text:
            continue
        
        # Split by sentence delimiters: . ? ! ।
        sentences = re.split(r'[.?!।]+', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        
        if not sentences:
            continue
        
        # If only one sentence, use the full utterance timing
        if len(sentences) == 1:
            segments.append({
                'index': index,
                'speaker': speaker,
                'raw_text': sentences[0],
                'start': utterance.start,
                'end': utterance.end,
            })
            index += 1
        else:
            # Distribute timing proportionally based on sentence length (character count)
            total_duration = utterance.end - utterance.start
            current_time = utterance.start
            total_chars = sum(len(s) for s in sentences)
            
            for sentence in sentences:
                sentence_chars = len(sentence)
                # Calculate proportional duration based on character count
                sentence_duration = (sentence_chars / total_chars) * total_duration if total_chars > 0 else total_duration / len(sentences)
                sentence_end = current_time + sentence_duration
                
                segments.append({
                    'index': index,
                    'speaker': speaker,
                    'raw_text': sentence,
                    'start': current_time,
                    'end': sentence_end,
                })
                
                index += 1
                current_time = sentence_end

    return segments


def write_srt(segments: list[dict], srt_path: str, language: str) -> str:
    """Write SRT with translation for each segment"""
    log(f'Writing SRT with {len(segments)} segments for language: {language}')
    lines = []
    for segment in segments:
        raw_text = segment['raw_text']
        log(f'Segment {segment["index"]}: raw_text="{raw_text}"')
        # Translate each segment individually
        translated_text = translate_text(raw_text, language)
        segment['translated_text'] = translated_text
        log(f'Segment {segment["index"]}: translated_text="{translated_text}"')

        lines.append(
            f"{segment['index']}\n"
            f"{format_time(segment['start'])} --> {format_time(segment['end'])}\n"
            f"[Speaker {segment['speaker']}] {translated_text}\n"
        )
    with open(srt_path, 'w', encoding='utf-8') as out:
        out.write('\n'.join(lines))
    log(f'SRT written to {srt_path}')
    return srt_path




def generate_dubbed_audio(segments: list[dict], output_wav: str, language: str, reference_audio: str | None, voice_gender: str = 'female') -> str:
    """Enhanced Azure TTS with proper timing and voice selection"""

    if not segments:
        raise RuntimeError('No segments available to synthesize.')

    # Azure Speech configuration
    speech_config = speechsdk.SpeechConfig(subscription=AZURE_SPEECH_KEY, region=AZURE_REGION)

    # Enhanced voice mapping with male/female options
    voice_map = {
        'female': {
            'hi': 'hi-IN-SwaraNeural',
            'te': 'te-IN-ShrutiNeural',
            'ta': 'ta-IN-PallaviNeural',
            'bn': 'bn-IN-TanishaaNeural',
            'mr': 'mr-IN-AarohiNeural',
            'ur': 'ur-IN-GulNeural',
            'en': 'en-US-AriaNeural',
            'es': 'es-ES-ElviraNeural',
            'fr': 'fr-FR-DeniseNeural',
            'de': 'de-DE-KatjaNeural',
            'ja': 'ja-JP-NanamiNeural',
            'ko': 'ko-KR-SunHiNeural',
            'zh': 'zh-CN-XiaoxiaoNeural',
        },
        'male': {
            'hi': 'hi-IN-MadhurNeural',
            'te': 'te-IN-MohanNeural',
            'ta': 'ta-IN-ValluvarNeural',
            'bn': 'bn-IN-BashkarNeural',
            'mr': 'mr-IN-ManoharNeural',
            'ur': 'ur-IN-SalmanNeural',
            'en': 'en-US-DavisNeural',
            'es': 'es-ES-AlvaroNeural',
            'fr': 'fr-FR-HenriNeural',
            'de': 'de-DE-ConradNeural',
            'ja': 'ja-JP-KeitaNeural',
            'ko': 'ko-KR-InJoonNeural',
            'zh': 'zh-CN-YunxiNeural',
        }
    }

    # Select voice based on gender and language
    normalized_lang = language.lower().split('-')[0]
    selected_voice = voice_map.get(voice_gender, voice_map['female']).get(normalized_lang, 'en-US-AriaNeural')
    speech_config.speech_synthesis_voice_name = selected_voice
    
    # Set the language based on the target language
    lang_code_map = {
        'hi': 'hi-IN',
        'ur': 'ur-IN', 
        'en': 'en-US',
        'es': 'es-ES',
        'fr': 'fr-FR',
        'de': 'de-DE',
        'ja': 'ja-JP',
        'ko': 'ko-KR',
        'zh': 'zh-CN',
        'pt': 'pt-BR',
        'ru': 'ru-RU',
        'ar': 'ar-SA',
        'it': 'it-IT',
        'nl': 'nl-NL',
        'pl': 'pl-PL',
        'tr': 'tr-TR',
    }
    speech_config.speech_synthesis_language = lang_code_map.get(normalized_lang, 'en-US')

    log(f'Using Azure voice: {selected_voice} ({voice_gender}) for language: {language} ({speech_config.speech_synthesis_language})')
    log(f'Generating Azure TTS audio for {len(segments)} segments...')

    total_duration = max(segment['end'] for segment in segments)
    final_audio = AudioSegment.silent(duration=total_duration)

    successful_segments = 0

    for i, segment in enumerate(segments):
        text = segment.get('translated_text', segment['raw_text'])
        log(f'Segment {i+1}: using text="{text}" (translated={segment.get("translated_text") is not None})')
        if not text:
            continue

        start_ms = int(segment['start'])
        end_ms = int(segment['end'])
        duration_ms = end_ms - start_ms

        if len(text) < 2 or duration_ms < 200:
            continue

        try:
            log(f'[{i+1}/{len(segments)}] "{text[:30]}..." ({duration_ms}ms)')

            # Generate TTS using Azure
            temp_wav = f"{output_wav.rsplit('.', 1)[0]}_temp_{i}.wav"
            audio_config = speechsdk.audio.AudioOutputConfig(filename=temp_wav)

            synthesizer = speechsdk.SpeechSynthesizer(
                speech_config=speech_config,
                audio_config=audio_config
            )

            result = synthesizer.speak_text_async(text).get()

            if result.reason == speechsdk.ResultReason.SynthesizingAudioCompleted:
                # Load and process the generated audio
                speech = AudioSegment.from_wav(temp_wav)
                speech = normalize(speech) + 6

                generated_duration = len(speech)
                log(f'  Generated: {generated_duration}ms, Target: {duration_ms}ms')

                # Smart duration adjustment
                if generated_duration > duration_ms:
                    # Speed up audio to fit timing (max 1.8x speed)
                    speed_factor = min(generated_duration / duration_ms, 1.8)
                    speech = speech.speedup(playback_speed=speed_factor)
                    log(f'  Speeding up by {speed_factor:.1f}x')

                    # Trim to exact duration after speedup
                    speech = speech[:duration_ms]

                elif generated_duration < duration_ms:
                    # Add silence padding to match timing
                    padding = duration_ms - generated_duration
                    speech = speech + AudioSegment.silent(duration=padding)
                    log(f'  Added {padding}ms silence padding')

                # Ensure timeline extends to accommodate audio
                required_end_time = start_ms + len(speech)
                if len(final_audio) < required_end_time:
                    extension_needed = required_end_time - len(final_audio)
                    final_audio = final_audio + AudioSegment.silent(duration=extension_needed)
                    log(f'  Extended timeline by {extension_needed}ms')

                # Overlay on timeline with exact positioning
                final_audio = final_audio.overlay(speech, position=start_ms)
                successful_segments += 1

                # Cleanup temp file
                os.remove(temp_wav)
                log(f'  Success - positioned at {start_ms/1000:.1f}s')
            else:
                log(f'  Azure TTS failed: {result.reason}')

        except Exception as e:
            log(f'  Error: {e}')
            continue

    if successful_segments == 0:
        raise RuntimeError('No audio generated')

    # Export final audio
    final_audio.export(output_wav, format='wav', parameters=['-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '2'])

    log(f'Azure TTS Complete: Voice={selected_voice}, Segments={successful_segments}/{len(segments)}, Duration={len(final_audio)/1000:.1f}s')

    return output_wav

# ================= BACKGROUND JOB SYSTEM =================

def process_job(job_id: str):
    job = get_job(job_id)
    try:
        update_job(job_id, 'downloading', 10, 'Downloading or checking input')
        work_dir = os.path.join(app.config['WORK_DIR'], job_id)
        os.makedirs(work_dir, exist_ok=True)

        if job['video_url']:
            download_folder = os.path.join(app.config['UPLOAD_FOLDER'], 'youtube_downloads')
            os.makedirs(download_folder, exist_ok=True)
            video_path = download_video(job['video_url'], job['quality'], download_folder)
        else:
            if not job['upload_path'] or not os.path.exists(job['upload_path']):
                raise RuntimeError('Uploaded file was not saved correctly.')
            video_path = job['upload_path']

        audio_path = os.path.join(work_dir, 'source_audio.wav')
        update_job(job_id, 'extracting_audio', 25, 'Extracting audio from video')
        extract_audio(video_path, audio_path)

        update_job(job_id, 'transcribing', 35, 'Transcribing audio')
        transcript = transcribe_audio(audio_path)

        update_job(job_id, 'translating', 50, 'Generating subtitle segments')
        segments = build_segments(transcript)
        if not segments:
            raise RuntimeError('Unable to build subtitle segments.')

        srt_path = os.path.join(work_dir, 'translated_subtitles.srt')
        write_srt(segments, srt_path, job['language'])

        update_job(job_id, 'synthesizing', 65, 'Generating dubbed speech')
        dubbed_audio = os.path.join(work_dir, 'dubbed_audio.wav')
        generate_dubbed_audio(segments, dubbed_audio, job['language'], job.get('reference_audio'), job['voice_gender'])

        update_job(job_id, 'merging', 85, 'Merging dubbed audio into video')
        merged_video = os.path.join(work_dir, 'merged_video.mp4')
        merge_video_with_audio(video_path, dubbed_audio, merged_video)

        update_job(job_id, 'burning_subtitles', 95, 'Embedding subtitles into video')
        output_name = f"processed_{sanitize_filename(os.path.splitext(os.path.basename(video_path))[0])}_{job_id}.mp4"
        final_output = os.path.join(app.config['OUTPUT_FOLDER'], output_name)
        embed_subtitles(merged_video, srt_path, final_output)

        update_job(job_id, 'finished', 100, 'Processing complete', {
            'output_url': f"/static/processed/{output_name}",
            'filename': output_name,
        })

    except Exception as exc:
        set_job_error(job_id, str(exc))
        log(f'Job failed: {exc}')
    finally:
        if os.path.exists(work_dir):
            try:
                shutil.rmtree(work_dir)
            except Exception:
                pass


def start_background_job(video_url: str, upload_path: str | None, ref_audio_path: str | None, language: str, voice_gender: str, quality: str) -> str:
    job_id = create_job(video_url, upload_path, ref_audio_path, language, voice_gender, quality)
    thread = threading.Thread(target=process_job, args=(job_id,), daemon=True)
    thread.start()
    return job_id

# ================= ROUTES =================

@app.route('/', methods=['GET'])
def index():
    return render_template('index.html')

@app.route('/submit', methods=['POST'])
def submit():
    video_url = request.form.get('video_url', '').strip()
    language = request.form.get('language', 'hi').strip() or 'hi'
    voice_gender = request.form.get('voice_gender', 'female')
    quality = request.form.get('quality', 'best')
    upload_path = None
    reference_path = None

    if video_url and request.files.get('video_file'):
        return jsonify({'error': 'Please choose either a YouTube URL or upload a file, not both.'}), 400

    if not video_url and not request.files.get('video_file'):
        return jsonify({'error': 'Please provide a YouTube URL or upload a video file.'}), 400

    if request.files.get('video_file'):
        video_file = request.files['video_file']
        if video_file.filename == '':
            return jsonify({'error': 'No video file selected.'}), 400
        if not allowed_extension(video_file.filename, app.config['ALLOWED_VIDEO_EXTENSIONS']):
            return jsonify({'error': 'Unsupported video file type.'}), 400
        upload_path = save_upload(video_file, app.config['UPLOAD_FOLDER'])

    if request.files.get('voice_ref'):
        voice_ref = request.files['voice_ref']
        if voice_ref.filename:
            if not allowed_extension(voice_ref.filename, app.config['ALLOWED_AUDIO_EXTENSIONS']):
                return jsonify({'error': 'Unsupported reference audio file type.'}), 400
            reference_path = save_upload(voice_ref, app.config['UPLOAD_FOLDER'])

    job_id = start_background_job(video_url, upload_path, reference_path, language, voice_gender, quality)
    return jsonify({'job_id': job_id, 'message': 'Processing started', 'status_url': f'/status/{job_id}'})

@app.route('/status/<job_id>', methods=['GET'])
def status(job_id):
    return jsonify(get_job(job_id))

@app.route('/download/<filename>')
def download(filename):
    return send_from_directory(app.config['OUTPUT_FOLDER'], filename, as_attachment=True)

@app.route('/health')
def health():
    return jsonify({'status': 'healthy', 'coqui': COQUI_AVAILABLE, 'azure': AZURE_AVAILABLE})

if __name__ == '__main__':
    log('Preloading NLLB-200 translator...')
    try:
        load_nllb_translator()
    except Exception as e:
        log(f'WARNING: Failed to preload NLLB: {e}. Will load on first use.')
    app.run(debug=False, threaded=True, host='0.0.0.0', port=5000, use_reloader=False)



