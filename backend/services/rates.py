"""What the AI providers cost us per call: the same figures Settings > Transcription uses, in one place.

Used to report each day's raw provider cost to the InspectPro Platform."""

USD_TO_GBP = 0.79
WHISPER_PER_MIN_USD = 0.006
HAIKU_IN_PER_1M_USD, HAIKU_OUT_PER_1M_USD = 1.00, 5.00        # item / room / full transcription
OPUS_IN_PER_1M_USD, OPUS_OUT_PER_1M_USD = 15.00, 75.00        # photo classification
SONNET_IN_PER_1M_USD, SONNET_OUT_PER_1M_USD = 3.00, 15.00     # PDF import


def row_cost_usd(row) -> float:
    """Provider cost of one TranscriptionUsage row."""
    tokens_in, tokens_out = row.input_tokens or 0, row.output_tokens or 0
    if row.call_type == 'photo':
        return tokens_in / 1e6 * OPUS_IN_PER_1M_USD + tokens_out / 1e6 * OPUS_OUT_PER_1M_USD
    if row.call_type == 'pdf_import':
        return tokens_in / 1e6 * SONNET_IN_PER_1M_USD + tokens_out / 1e6 * SONNET_OUT_PER_1M_USD
    return ((row.audio_seconds or 0) / 60 * WHISPER_PER_MIN_USD
            + tokens_in / 1e6 * HAIKU_IN_PER_1M_USD + tokens_out / 1e6 * HAIKU_OUT_PER_1M_USD)


def row_cost_gbp(row) -> float:
    return row_cost_usd(row) * USD_TO_GBP
