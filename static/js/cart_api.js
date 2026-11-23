/**
 * Cart & Order Management API Client
 * Base URL: http://127.0.0.1:8000/api
 */

const API_BASE_URL = window.location.origin ? `${window.location.origin}/api` : 'http://127.0.0.1:8000/api';

/**
 * Add customized item to cart
 * @param {Object} params
 * @param {number} params.productId - Product ID
 * @param {number} [params.quantity=1] - Quantity
 * @param {string} [params.size] - Selected size (e.g. 'S', 'M', 'L', 'XL', 'XXL', 'Custom')
 * @param {Object} [params.measurements] - Measurement details object e.g. { chest: '40 in', length: '28 in' }
 * @param {File} [params.userFrontImageFile] - User uploaded front source image file
 * @param {File} [params.userBackImageFile] - User uploaded back source image file
 * @param {string} [params.generatedFrontImagePath] - Path or URL of generated front mockup
 * @param {string} [params.generatedBackImagePath] - Path or URL of generated back mockup
 * @param {Array<string>} [params.generatedImages] - Array of generated mockup image URLs
 * @param {Object} [params.customDetails] - Optional metadata (text, colors, etc.)
 */
async function addToCart({
  productId,
  quantity = 1,
  size,
  measurements,
  userFrontImageFile,
  userBackImageFile,
  generatedFrontImagePath,
  generatedBackImagePath,
  generatedImages,
  customDetails
}) {
  let response;

  if (userFrontImageFile || userBackImageFile) {
    const formData = new FormData();
    formData.append('product_id', productId);
    formData.append('quantity', quantity);
    
    if (size) formData.append('size', size);
    if (measurements) formData.append('measurements', JSON.stringify(measurements));
    
    if (userFrontImageFile) formData.append('user_front_image', userFrontImageFile);
    if (userBackImageFile) formData.append('user_back_image', userBackImageFile);

    if (generatedFrontImagePath) formData.append('generated_front_image_path', generatedFrontImagePath);
    if (generatedBackImagePath) formData.append('generated_back_image_path', generatedBackImagePath);
    if (generatedImages) formData.append('generated_images', JSON.stringify(generatedImages));
    if (customDetails) formData.append('custom_details', JSON.stringify(customDetails));

    response = await fetch(`${API_BASE_URL}/cart/add/`, {
      method: 'POST',
      body: formData,
    });
  } else {
    response = await fetch(`${API_BASE_URL}/cart/add/`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        product_id: productId,
        quantity: quantity,
        size: size,
        measurements: measurements,
        generated_front_image_path: generatedFrontImagePath,
        generated_back_image_path: generatedBackImagePath,
        generated_images: generatedImages,
        custom_details: customDetails,
      }),
    });
  }

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Failed to add item to cart');
  }
  return data;
}

/**
 * Get current user / session cart
 */
async function getCart() {
  const response = await fetch(`${API_BASE_URL}/cart/`, {
    method: 'GET',
    headers: {
      'Content-Type': 'application/json',
    },
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Failed to fetch cart');
  }
  return data;
}

/**
 * Update quantity for a cart item
 * @param {number} itemId - Cart item ID
 * @param {number} quantity - New quantity
 */
async function updateCartItemQuantity(itemId, quantity) {
  const response = await fetch(`${API_BASE_URL}/cart/items/${itemId}/`, {
    method: 'PATCH',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ quantity }),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Failed to update item quantity');
  }
  return data;
}

/**
 * Remove an item from cart
 * @param {number} itemId - Cart item ID
 */
async function removeCartItem(itemId) {
  const response = await fetch(`${API_BASE_URL}/cart/items/${itemId}/`, {
    method: 'DELETE',
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Failed to remove item from cart');
  }
  return data;
}

/**
 * Checkout cart and create an order
 * @param {Object} params
 * @param {string} [params.shippingAddress] - Shipping address
 * @param {string} [params.notes] - Order notes
 */
async function checkoutOrder({ shippingAddress, notes }) {
  const response = await fetch(`${API_BASE_URL}/orders/checkout/`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      shipping_address: shippingAddress,
      notes: notes,
    }),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Checkout failed');
  }
  return data;
}

/**
 * Get user orders list
 */
async function getOrders() {
  const response = await fetch(`${API_BASE_URL}/orders/`, {
    method: 'GET',
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.message || 'Failed to fetch orders');
  }
  return data;
}

// Export functions for ES modules or global window object
if (typeof module !== 'undefined' && module.exports) {
  module.exports = {
    addToCart,
    getCart,
    updateCartItemQuantity,
    removeCartItem,
    checkoutOrder,
    getOrders,
  };
}




