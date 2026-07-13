// AetherOS Main Javascript Utilities

// Helper to copy text to clipboard
function copyToClipboard(text, buttonElement) {
    navigator.clipboard.writeText(text).then(() => {
        const originalHTML = buttonElement.innerHTML;
        buttonElement.innerHTML = '<i class="ti ti-check"></i>';
        buttonElement.style.color = '#10b981'; // accent-emerald
        
        setTimeout(() => {
            buttonElement.innerHTML = originalHTML;
            buttonElement.style.color = '';
        }, 1500);
    }).catch(err => {
        console.error('Failed to copy: ', err);
    });
}

// Toggle password display inside vault card
function togglePassword(inputId, buttonElement) {
    const valueEl = document.getElementById(inputId);
    const iconEl = buttonElement.querySelector('i');
    
    if (valueEl.dataset.hidden === "true") {
        valueEl.textContent = valueEl.dataset.actualValue;
        valueEl.dataset.hidden = "false";
        iconEl.className = "ti ti-eye-off";
    } else {
        valueEl.textContent = "••••••••••••";
        valueEl.dataset.hidden = "true";
        iconEl.className = "ti ti-eye";
    }
}

// Initialize listeners on HTMX swaps
document.body.addEventListener('htmx:afterSwap', function(evt) {
    // Re-initialize any components or plugins here if needed
    console.log("HTMX Swap completed: ", evt.detail.target.id);
});

// Flash messages auto-dismiss
document.addEventListener("DOMContentLoaded", () => {
    const alerts = document.querySelectorAll(".alert-auto-dismiss");
    alerts.forEach(alert => {
        setTimeout(() => {
            alert.style.opacity = '0';
            alert.style.transition = 'opacity 0.5s ease-out';
            setTimeout(() => alert.remove(), 500);
        }, 4000);
    });
});
