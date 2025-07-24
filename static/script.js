
document.getElementById("visitorForm").addEventListener("submit", function (e) {
    e.preventDefault();

    const data = {
        name: document.getElementById("name").value,
        contact: document.getElementById("contact").value,
        purpose: document.getElementById("purpose").value,
        timeIn: document.getElementById("timeIn").value,
        timeOut: document.getElementById("timeOut").value,
    };

    fetch("/submit", {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(data)
    })
    .then(response => response.json())
    .then(result => {
        document.getElementById("message").textContent = result.message;
        document.getElementById("visitorForm").reset();
    })
    .catch(error => {
        document.getElementById("message").textContent = "Error submitting form.";
        console.error("Error:", error);
    });
});
