// Reload the status page every 5 s only when the tab is visible.
setInterval(function(){ if (!document.hidden) location.reload(); }, 5000);
