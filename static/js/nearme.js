// "Near me": sorts cards by distance using the device's location.
// The location is used only inside this browser page; it is never sent to the server.
function distanceKm(lat1, lon1, lat2, lon2) {  // haversine formula
  const r = 6371, rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad, dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * r * Math.asin(Math.sqrt(a));
}

function nearMe(button) {
  const status = document.getElementById('nearStatus');
  if (!navigator.geolocation) { status.textContent = 'Your browser cannot share location. Use the country filter instead.'; return; }
  button.disabled = true;
  status.textContent = 'Finding your location…';
  navigator.geolocation.getCurrentPosition(pos => {
    const { latitude, longitude } = pos.coords;
    const list = document.getElementById('nearList');
    const items = [...list.querySelectorAll('[data-lat]')];
    items.forEach(el => {
      const km = distanceKm(latitude, longitude, +el.dataset.lat, +el.dataset.lon);
      el.dataset.km = km;
      const label = el.querySelector('.bl-distance');
      if (label) label.textContent = km < 1 ? 'Less than 1 km away' : (km < 100 ? km.toFixed(1) : Math.round(km).toLocaleString()) + ' km away';
    });
    items.sort((a, b) => a.dataset.km - b.dataset.km).forEach(el => list.appendChild(el));
    status.textContent = 'Sorted by distance from you. Your location stays on this device.';
    button.disabled = false;
  }, () => {
    status.textContent = 'Location was not shared. You can still filter by country.';
    button.disabled = false;
  }, { timeout: 10000 });
}
