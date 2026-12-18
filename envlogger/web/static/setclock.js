// Fill the hidden field with the laptop's current time (whole seconds) just before submit.
document.getElementById("setclock").addEventListener("submit", function () {
  document.getElementById("epoch_s").value = Math.round(Date.now() / 1000);
});
