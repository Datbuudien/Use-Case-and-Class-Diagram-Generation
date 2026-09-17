/** Saves a URL (data: or blob:) as a file through a temporary link. */
export function downloadUrl(url: string, fileName: string): void {
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.rel = 'noopener'
  document.body.append(link)
  link.click()
  link.remove()
}

export function downloadBlob(blob: Blob, fileName: string): void {
  const url = URL.createObjectURL(blob)
  downloadUrl(url, fileName)
  // The download has started from the click; release the object URL once the event loop moves on.
  setTimeout(() => URL.revokeObjectURL(url), 0)
}
