"use strict";
{
  const byId = id => document.getElementById(id);
  const sunset = byId("sunset");
  const valley = byId("valley");
  const pictures = [byId("pic1"), byId("pic2")];
  const changePhoto = index => {
    sunset.hidden = index === 1;
    valley.hidden = index === 0;
    byId("caption").textContent = index === 0 ? "01 云海 #1.png" : "02 山谷 (青).png";
    pictures.forEach((button, n) => button.setAttribute("aria-pressed", String(n === index)));
  };
  pictures.forEach((button, index) => {
    button.addEventListener("click", () => changePhoto(index));
    button.addEventListener("keydown", event => {
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      const next = event.key === "ArrowLeft" ? 0 : 1;
      changePhoto(next);
      pictures[next].focus();
    });
  });
  changePhoto(0);
  document.querySelector(".switch").hidden = false;

  const options = [...document.querySelectorAll("#picker input")];
  const command = byId("command");
  const missing = byId("missing");
  const update = () => {
    const selected = options.filter(option => option.checked);
    const packages = [document.querySelector(".base"), ...selected].map(row => row.dataset.package);
    command.textContent = "sudo pacman -U " + packages.map(name => "./packages/" + name).join(" ");
    byId("hint").textContent = "";
    byId("count").textContent = "已选核心和 " + selected.length + " 个组件，共 " + packages.length + " 个包";
    missing.hidden = selected.some(option => option.value === "raster");
    const hasImages = document.querySelector("#picker fieldset input:checked");
    missing.textContent = hasImages ? "未选常规图像，不能打开本手册的两张 PNG 样图。" :
      "尚未选择解码格式。可以安装，但要先加装图像组件才能看图。";
  };
  options.forEach(option => option.addEventListener("change", update));
  byId("reset").addEventListener("click", () => {
    options.forEach(option => { option.checked = option.value === "raster"; });
    update();
  });
  byId("select").addEventListener("click", () => {
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(command);
    selection.removeAllRanges();
    selection.addRange(range);
    byId("hint").textContent = "按 Ctrl+C 复制，检查命令后再运行。";
  });
  update();
  byId("picker").hidden = false;
  document.querySelector(".transfer").hidden = false;
}
