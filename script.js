function switchSearchTab(type) {
    const productTab = document.getElementById("searchProduct");
    const linkTab = document.getElementById("searchLink");
    const buttons = document.querySelectorAll(".search-tab");

    if (type === "product") {
        productTab.classList.add("active");
        linkTab.classList.remove("active");
    } else {
        linkTab.classList.add("active");
        productTab.classList.remove("active");
    }

    buttons.forEach(btn => btn.classList.remove("active"));
    if (type === "product") {
        buttons[0].classList.add("active");
    } else {
        buttons[1].classList.add("active");
    }
}

function scrollToSection(id) {
    const el = document.getElementById(id);
    if (el) {
        el.scrollIntoView({ behavior: "smooth" });
    }
}
function switchSearchTab(type) {
    const productTab = document.getElementById("searchProduct");
    const linkTab = document.getElementById("searchLink");
    const buttons = document.querySelectorAll(".search-tab");

    if (type === "product") {
        productTab.classList.add("active");
        linkTab.classList.remove("active");
    } else {
        linkTab.classList.add("active");
        productTab.classList.remove("active");
    }

    buttons.forEach(btn => btn.classList.remove("active"));
    if (type === "product") {
        buttons[0].classList.add("active");
    } else {
        buttons[1].classList.add("active");
    }
}

function scrollToSection(id) {
    const el = document.getElementById(id);
    if (el) {
        el.scrollIntoView({ behavior: "smooth" });
    }
}
