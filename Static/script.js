// Funcionalidad para el formulario de nueva venta
document.addEventListener('DOMContentLoaded', function() {
    // Agregar nuevo producto
    const addProductBtn = document.getElementById('add-product');
    if (addProductBtn) {
        addProductBtn.addEventListener('click', addProductRow);
    }

    // Calcular totales
    document.addEventListener('input', calculateTotals);
    document.addEventListener('change', calculateTotals);

    // Eliminar producto
    document.addEventListener('click', function(e) {
        if (e.target.classList.contains('remove-product')) {
            e.target.closest('.producto-row').remove();
            calculateTotals();
        }
    });

    // Cambios en selección de producto
    document.addEventListener('change', function(e) {
        if (e.target.classList.contains('producto-select')) {
            updateProductPrice(e.target);
        }
    });

    // Inicializar cálculos
    calculateTotals();
});

function addProductRow() {
    const container = document.getElementById('productos-container');
    const firstRow = container.querySelector('.producto-row');
    const newRow = firstRow.cloneNode(true);
    
    // Limpiar valores
    newRow.querySelector('.producto-select').selectedIndex = 0;
    newRow.querySelector('input[type="number"]').value = 1;
    newRow.querySelector('.precio-display').value = '';
    newRow.querySelector('.subtotal-display').value = '';
    
    container.appendChild(newRow);
    calculateTotals();
}

function updateProductPrice(select) {
    const row = select.closest('.producto-row');
    const precio = select.selectedOptions[0]?.dataset.precio || '0';
    const precioDisplay = row.querySelector('.precio-display');
    
    precioDisplay.value = '$' + parseFloat(precio).toFixed(2);
    calculateProductSubtotal(row);
}

function calculateProductSubtotal(row) {
    const select = row.querySelector('.producto-select');
    const cantidadInput = row.querySelector('input[type="number"]');
    const subtotalDisplay = row.querySelector('.subtotal-display');
    
    const precio = parseFloat(select.selectedOptions[0]?.dataset.precio || 0);
    const cantidad = parseInt(cantidadInput.value) || 0;
    const subtotal = precio * cantidad;
    
    subtotalDisplay.value = '$' + subtotal.toFixed(2);
    return subtotal;
}

function calculateTotals() {
    const rows = document.querySelectorAll('.producto-row');
    let total = 0;
    
    rows.forEach(row => {
        total += calculateProductSubtotal(row);
    });
    
    const totalDisplay = document.getElementById('total-venta');
    if (totalDisplay) {
        totalDisplay.textContent = '$' + total.toFixed(2);
    }
}

// Auto-hide flash messages
setTimeout(() => {
    const flashes = document.querySelectorAll('.flash');
    flashes.forEach(flash => {
        flash.style.transition = 'opacity 0.5s ease';
        flash.style.opacity = '0';
        setTimeout(() => flash.remove(), 500);
    });
}, 5000);