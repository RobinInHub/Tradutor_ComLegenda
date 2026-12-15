# Tradutor_ComLegenda

Legendas ao vivo do **áudio que o computador está tocando** (YouTube, vídeos, reuniões): captura loopback, transcreve com faster-whisper, traduz para português do Brasil e mostra numa janela sobreposta. Salva `.srt` e `.txt`.

## Instalação (Windows)

1. Instale o Python 3.12 e, para GPU, o driver NVIDIA atualizado.
2. Rode `setup.bat`. Ele cria o `.venv`, instala tudo (incluindo cuBLAS/cuDNN via pip) e cria o atalho **Legenda PT** na área de trabalho.
3. Abra o atalho (ou `Legenda.vbs`). Não abre console.

## Interface

A janela "Legenda PT" tem os campos principais: modelo (nome ou pasta), dispositivo (auto/cuda/cpu), idiomas, tradutor, dispositivo de áudio, fonte, linhas, tempo na tela e sensibilidade. **Iniciar** carrega o modelo e abre a legenda flutuante; **Parar** fecha a legenda; **Salvar configurações** grava o `config.yaml`. O registro (frases, latências e erros) aparece na própria janela e em `legenda.log`.

Legenda flutuante: arraste com o botão esquerdo; botão direito ou Esc fecha. Texto parcial em amarelo, final em branco.

## Linha de comando (opcional)

```
.venv\Scripts\python main.py                 # usa config.yaml
.venv\Scripts\python main.py --list-devices
.venv\Scripts\python main.py --model C:/modelos/whisper-small --no-overlay
```

Linux: `sudo apt install libportaudio2 python3-tk`, `pip install -r requirements.txt` e `python app.pyw` ou `python main.py`. O áudio vem de um dispositivo "monitor" do PulseAudio/PipeWire.

## Estrutura

- `app.pyw`: interface gráfica. `Legenda.vbs`: inicia sem console.
- `pipeline.py`: liga captura, ASR e tradução; grava `.srt`/`.txt`.
- `audio_capture.py`: loopback WASAPI/monitor, quadros de 30 ms, 16 kHz mono; descarta áudio antigo.
- `asr.py`: faster-whisper (CUDA float16, senão CPU int8), warm-up, parciais e finais.
- `translator.py`: Argos (offline), DeepL/Google (`DEEPL_API_KEY`/`GOOGLE_API_KEY`), cache.
- `overlay.py`: legenda flutuante (Tkinter). `config.py` e `config.yaml`: configurações.

## Modelo sem internet

Se o download do Hugging Face travar, baixe os arquivos de `Systran/faster-whisper-small` (`config.json`, `model.bin`, `tokenizer.json`, `vocabulary.txt`) para uma pasta e informe essa pasta no campo Modelo (ex.: `C:/modelos/whisper-small`). Se algum arquivo opcional não existir no repositório, não salve a mensagem de erro no lugar dele.

## GPU

Com `device: auto` o programa tenta CUDA e faz um warm-up; se falhar, usa CPU e registra o motivo em `legenda.log`. Use sempre o Python do `.venv` (é onde ficam as DLLs de cuBLAS/cuDNN). A compatibilidade depende do driver e da versão do ctranslate2.

## Tradução

O Argos usa o separador de frases MiniSBD (`ARGOS_CHUNK_TYPE`), definido pelo programa, para evitar o download de recursos do Stanza. Os pacotes de idioma são baixados na primeira tradução.

## Velocidade x precisão

- Mais rápido: `tiny` ou `base`, `beam_size: 1`, `step_s` maior, `max_utterance_s` menor.
- Mais preciso: `small` ou `distil-large-v3` (inglês) na GPU, `beam_size: 3-5`, `endpoint_silence_s` maior.
- Legenda passa rápido demais: aumente `hide_after_s`, `endpoint_silence_s` e `step_s`; use 3 linhas.
- Sem legenda: reduza `energy_threshold`. Ruído demais: aumente.
- `translator: whisper` só traduz para inglês.
