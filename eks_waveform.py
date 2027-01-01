"""Bounded, sampled amplitude envelope from decoded user audio (no new dependencies)."""
import math

def amplitude_envelope(raw, sample_bits=-16, channels=2, bins=320):
    """A fixed-size relative RMS/peak envelope, sampled evenly across frames."""
    if sample_bits != -16 or not 1 <= channels <= 8 or bins < 1:
        return ()
    samples=memoryview(raw).cast("B").cast("h")
    frames=len(samples)//channels
    if not frames:return ()
    bins=min(bins,frames)
    result=[]
    for i in range(bins):
        lo=i*frames//bins
        hi=(i+1)*frames//bins
        stride=max(1,(hi-lo)//96)
        peak=0;energy=0;count=0
        for frame in range(lo,hi,stride):
            for ch in range(channels):
                value=abs(samples[frame*channels+ch])
                peak=max(peak,value);energy+=value*value;count+=1
        result.append((.7*math.sqrt(energy/max(1,count))+.3*peak)/32768.)
    maximum=max(result,default=0)
    return tuple(min(1., v/max(.05,maximum)) for v in result)

def sound_envelope(sound, mixer_format):
    """Prefer a zero-copy PCM buffer; use a bounded raw copy as fallback."""
    rate,bits,channels=mixer_format
    if bits != -16:return ()
    try:
        return amplitude_envelope(sound.get_buffer(),bits,channels)
    except (TypeError,BufferError,ValueError,AttributeError):
        if sound.get_length()*rate*channels*2 > 64*1024*1024:
            return ()
        return amplitude_envelope(sound.get_raw(),bits,channels)
