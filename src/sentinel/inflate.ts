import { promisify } from 'node:util'
import { inflate } from 'node:zlib'
import { addDecoder, BaseDecoder } from 'geotiff'

const inflateAsync = promisify(inflate)

/** Decompresses with native zlib, off the thread that serves requests. */
class NativeDeflate extends BaseDecoder {
  override async decodeBlock(buffer: ArrayBufferLike): Promise<ArrayBufferLike> {
    const data = await inflateAsync(new Uint8Array(buffer))
    return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength)
  }
}

// 8 and 32946 are the Deflate codes in TIFF.
export function useNativeInflate(): void {
  addDecoder([8, 32946], async () => NativeDeflate)
}
