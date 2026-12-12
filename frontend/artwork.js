export const artworkUrl = track => track && !track.is_demo
  ? `/api/media/${encodeURIComponent(track.id)}/artwork` : '';

export function coverArt(track) {
  const url = artworkUrl(track);
  return `<span class="track-cover" aria-hidden="true"><img alt="" loading="lazy" ${url ? `src="${url}"` : ''}></span>`;
}

document.addEventListener('load', event => {
  if (event.target.matches?.('.track-cover img')) event.target.classList.add('has-cover');
}, true);
